import logging
from dataclasses import dataclass

from ioss_common.workflow import IncidentStatus

from app.config import settings
from app.models import IncidentDetail, Team, UserProfile
from app.repositories.alert_catalog import list_alert_ownerships_for_alert
from app.repositories.incidents import (
    acquire_incident_notification_lease,
    complete_incident_notification,
    get_incident_detail,
    release_incident_notification_lease,
)
from app.repositories.teams import get_team_item
from app.repositories.users import get_user_profile_item
from app.services.email_service import send_incident_notification_email
from app.services.slack_service import send_incident_notification_slack_message

logger = logging.getLogger(__name__)


@dataclass
class IncidentOwnerContext:
    alert_key: str | None
    team: Team | None
    on_call_profile: UserProfile | None


@dataclass
class SlackNotificationTarget:
    channel_id: str
    assignee_line: str


def _notifications_enabled(config) -> bool:
    return bool(config.EMAIL_NOTIFICATIONS_ENABLED or config.SLACK_NOTIFICATIONS_ENABLED)


def _get_incident_skip_reason(incident_id: str, incident: IncidentDetail | None) -> str | None:
    if not incident:
        logger.info("Incident not found; skipping notification incident_id=%s", incident_id)
        return "missing"

    if incident.status is IncidentStatus.RESOLVED:
        logger.info("Incident resolved; no notification sent incident_id=%s", incident_id)
        return "resolved"

    return None


def _get_incident_alert_key(incident: IncidentDetail) -> str | None:
    alert_key = incident.grafana_metadata.get("alert_key")
    return alert_key if isinstance(alert_key, str) and alert_key else None


def _resolve_incident_owner_context(incident: IncidentDetail) -> IncidentOwnerContext:
    alert_key = _get_incident_alert_key(incident)
    if not alert_key:
        logger.info(
            "Incident missing alert_key; unable to resolve owner context incident_id=%s",
            incident.incident_id,
        )
        return IncidentOwnerContext(alert_key=None, team=None, on_call_profile=None)

    ownerships = list_alert_ownerships_for_alert(alert_key)
    if not ownerships:
        logger.info(
            "No team ownership found for incident alert_key=%s incident_id=%s",
            alert_key,
            incident.incident_id,
        )
        return IncidentOwnerContext(alert_key=alert_key, team=None, on_call_profile=None)

    team = get_team_item(ownerships[0].team_id)
    if not team:
        logger.info(
            "Owned team not found for incident alert_key=%s team_id=%s incident_id=%s",
            alert_key,
            ownerships[0].team_id,
            incident.incident_id,
        )
        return IncidentOwnerContext(alert_key=alert_key, team=None, on_call_profile=None)

    if not team.current_on_call_user_id:
        logger.info(
            "Team has no on-call assignee team_id=%s incident_id=%s",
            team.team_id,
            incident.incident_id,
        )
        return IncidentOwnerContext(alert_key=alert_key, team=team, on_call_profile=None)

    profile = get_user_profile_item(team.current_on_call_user_id)
    if not profile:
        logger.info(
            "On-call user profile not found user_id=%s team_id=%s incident_id=%s",
            team.current_on_call_user_id,
            team.team_id,
            incident.incident_id,
        )
        return IncidentOwnerContext(alert_key=alert_key, team=team, on_call_profile=None)

    return IncidentOwnerContext(alert_key=alert_key, team=team, on_call_profile=profile)


def _resolve_incident_email_recipients(incident: IncidentDetail) -> list[str]:
    context = _resolve_incident_owner_context(incident)
    profile = context.on_call_profile
    if not profile or not context.team:
        logger.info(
            "No email recipients resolved for incident incident_id=%s alert_key=%s",
            incident.incident_id,
            context.alert_key,
        )
        return []

    if not profile.email_opt_in or not profile.email:
        logger.info(
            "On-call user missing opted-in email user_id=%s team_id=%s incident_id=%s",
            profile.user_id,
            context.team.team_id,
            incident.incident_id,
        )
        return []

    logger.info(
        "Resolved on-call email recipient incident_id=%s alert_key=%s team_id=%s user_id=%s recipient=%s",
        incident.incident_id,
        context.alert_key,
        context.team.team_id,
        profile.user_id,
        profile.email,
    )
    return [profile.email]


def _resolve_incident_slack_target(incident: IncidentDetail) -> SlackNotificationTarget | None:
    context = _resolve_incident_owner_context(incident)
    if not context.team or not context.team.slack_channel_id:
        logger.info(
            "No Slack channel configured for incident incident_id=%s alert_key=%s",
            incident.incident_id,
            context.alert_key,
        )
        return None

    if not context.team.current_on_call_user_id:
        return SlackNotificationTarget(
            channel_id=context.team.slack_channel_id,
            assignee_line="No on-call user is configured for this incident.",
        )

    profile = context.on_call_profile
    if not profile or not profile.slack_opt_in or not profile.slack_user_id:
        return SlackNotificationTarget(
            channel_id=context.team.slack_channel_id,
            assignee_line="No on-call Slack recipient is configured for this incident.",
        )

    return SlackNotificationTarget(
        channel_id=context.team.slack_channel_id,
        assignee_line=f"On-call: <@{profile.slack_user_id}>",
    )


def _send_incident_email_notifications(
    incident: IncidentDetail, recipients: list[str], config=settings
) -> int:
    if not config.EMAIL_NOTIFICATIONS_ENABLED:
        logger.info("Email notifications disabled for incident_id=%s", incident.incident_id)
        return 0

    logger.info(
        "Dispatching incident email notifications incident_id=%s recipient_count=%s provider=%s",
        incident.incident_id,
        len(recipients),
        config.EMAIL_PROVIDER,
    )
    for recipient in recipients:
        send_incident_notification_email(recipient, incident, config=config)

    return len(recipients)


def _send_incident_slack_notification(
    incident: IncidentDetail, target: SlackNotificationTarget | None, config=settings
) -> list[str]:
    if not config.SLACK_NOTIFICATIONS_ENABLED:
        logger.info("Slack notifications disabled for incident_id=%s", incident.incident_id)
        return []
    if not target:
        return []

    send_incident_notification_slack_message(
        target.channel_id,
        incident,
        target.assignee_line,
        config=config,
    )
    return [target.channel_id]


def _process_leased_incident_notification(
    incident_id: str, lease_owner: str, config=settings
) -> str:
    incident = get_incident_detail(incident_id)
    skip_reason = _get_incident_skip_reason(incident_id, incident)
    if skip_reason:
        complete_incident_notification(incident_id, lease_owner, [], [])
        logger.info(
            "Incident notification workflow skipped after lease incident_id=%s skip_reason=%s",
            incident_id,
            skip_reason,
        )
        return skip_reason

    assert incident is not None
    email_recipients = _resolve_incident_email_recipients(incident)
    slack_target = _resolve_incident_slack_target(incident)
    logger.info(
        "Sending incident notifications incident_id=%s email_recipient_count=%s slack_channel=%s",
        incident_id,
        len(email_recipients),
        slack_target.channel_id if slack_target else "",
    )

    _send_incident_email_notifications(incident, email_recipients, config=config)
    slack_channels = _send_incident_slack_notification(incident, slack_target, config=config)

    complete_incident_notification(incident_id, lease_owner, email_recipients, slack_channels)
    logger.info(
        "Completed incident notification workflow incident_id=%s email_recipient_count=%s slack_channel_count=%s",
        incident_id,
        len(email_recipients),
        len(slack_channels),
    )
    return "sent"


def process_incident_notification(incident_id: str, lease_owner: str, config=settings) -> str:
    if not _notifications_enabled(config):
        logger.info("Notifications disabled; skipping incident_id=%s", incident_id)
        return "disabled"

    incident = get_incident_detail(incident_id)
    skip_reason = _get_incident_skip_reason(incident_id, incident)
    if skip_reason:
        return skip_reason

    logger.info(
        "Attempting to acquire incident notification lease incident_id=%s lease_owner=%s",
        incident_id,
        lease_owner,
    )
    if not acquire_incident_notification_lease(
        incident_id, lease_owner, config.NOTIFICATION_LEASE_SECONDS
    ):
        logger.info(
            "Incident notification already processed or lease still active incident_id=%s lease_owner=%s",
            incident_id,
            lease_owner,
        )
        return "already_processed"

    try:
        logger.info(
            "Acquired incident notification lease incident_id=%s lease_owner=%s",
            incident_id,
            lease_owner,
        )
        return _process_leased_incident_notification(incident_id, lease_owner, config=config)
    except Exception:
        release_incident_notification_lease(incident_id, lease_owner)
        logger.exception(
            "Released incident notification lease after failure incident_id=%s lease_owner=%s",
            incident_id,
            lease_owner,
        )
        raise
