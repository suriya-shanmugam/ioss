import logging

from ioss_common.workflow import IncidentStatus

from app.config import settings
from app.models import IncidentDetail
from app.repositories.alert_catalog import list_alert_ownerships_for_alert
from app.repositories.incidents import (
    acquire_incident_email_notification_lease,
    complete_incident_email_notification,
    get_incident_detail,
    release_incident_email_notification_lease,
)
from app.repositories.teams import get_team_item
from app.repositories.users import get_user_profile_item
from app.services.email_service import send_incident_notification_email

logger = logging.getLogger(__name__)


def _get_incident_skip_reason(incident_id: str, incident: IncidentDetail | None) -> str | None:
    if not incident:
        logger.info("Incident not found; skipping email notification incident_id=%s", incident_id)
        return "missing"

    if incident.status is IncidentStatus.RESOLVED:
        logger.info("Incident resolved; no email sent incident_id=%s", incident_id)
        return "resolved"

    return None


def _send_incident_notifications(
    incident: IncidentDetail, recipients: list[str], config=settings
) -> int:
    logger.info(
        "Dispatching incident email notifications incident_id=%s recipient_count=%s provider=%s",
        incident.incident_id,
        len(recipients),
        config.EMAIL_PROVIDER,
    )
    for recipient in recipients:
        send_incident_notification_email(recipient, incident, config=config)

    return len(recipients)


def _get_incident_alert_key(incident: IncidentDetail) -> str | None:
    alert_key = incident.grafana_metadata.get("alert_key")
    return alert_key if isinstance(alert_key, str) and alert_key else None


def _resolve_on_call_recipient_email(incident: IncidentDetail) -> str | None:
    alert_key = _get_incident_alert_key(incident)
    if not alert_key:
        logger.info(
            "Incident missing alert_key; unable to resolve on-call recipient incident_id=%s",
            incident.incident_id,
        )
        return None

    ownerships = list_alert_ownerships_for_alert(alert_key)
    if not ownerships:
        logger.info(
            "No team ownership found for incident alert_key=%s incident_id=%s",
            alert_key,
            incident.incident_id,
        )
        return None

    team = get_team_item(ownerships[0].team_id)
    if not team:
        logger.info(
            "Owned team not found for incident alert_key=%s team_id=%s incident_id=%s",
            alert_key,
            ownerships[0].team_id,
            incident.incident_id,
        )
        return None

    if not team.current_on_call_user_id:
        logger.info(
            "Team has no on-call assignee team_id=%s incident_id=%s",
            team.team_id,
            incident.incident_id,
        )
        return None

    profile = get_user_profile_item(team.current_on_call_user_id)
    if not profile:
        logger.info(
            "On-call user profile not found user_id=%s team_id=%s incident_id=%s",
            team.current_on_call_user_id,
            team.team_id,
            incident.incident_id,
        )
        return None

    if not profile.email_opt_in or not profile.email:
        logger.info(
            "On-call user missing opted-in email user_id=%s team_id=%s incident_id=%s",
            profile.user_id,
            team.team_id,
            incident.incident_id,
        )
        return None

    logger.info(
        "Resolved on-call email recipient incident_id=%s alert_key=%s team_id=%s user_id=%s recipient=%s",
        incident.incident_id,
        alert_key,
        team.team_id,
        profile.user_id,
        profile.email,
    )
    return profile.email


def _resolve_incident_notification_recipients(incident: IncidentDetail) -> list[str]:
    on_call_email = _resolve_on_call_recipient_email(incident)
    if on_call_email:
        return [on_call_email]

    logger.info(
        "No email recipients resolved for incident incident_id=%s alert_key=%s",
        incident.incident_id,
        _get_incident_alert_key(incident),
    )
    return []


def _process_leased_incident_email_notification(
    incident_id: str, lease_owner: str, config=settings
) -> str:
    incident = get_incident_detail(incident_id)
    skip_reason = _get_incident_skip_reason(incident_id, incident)
    if skip_reason:
        complete_incident_email_notification(incident_id, lease_owner, 0, [])
        logger.info(
            "Incident email workflow skipped after lease incident_id=%s skip_reason=%s",
            incident_id,
            skip_reason,
        )
        return skip_reason

    recipients = _resolve_incident_notification_recipients(incident)
    logger.info(
        "Sending incident email notifications incident_id=%s recipient_count=%s recipients=%s",
        incident_id,
        len(recipients),
        recipients,
    )
    assert incident is not None
    recipient_count = _send_incident_notifications(incident, recipients, config=config)

    complete_incident_email_notification(incident_id, lease_owner, recipient_count, recipients)
    logger.info(
        "Completed email notification workflow incident_id=%s recipient_count=%s",
        incident_id,
        recipient_count,
    )
    return "sent"


def process_incident_email_notification(incident_id: str, lease_owner: str, config=settings) -> str:
    if not config.EMAIL_NOTIFICATIONS_ENABLED:
        logger.info("Email notifications disabled; skipping incident_id=%s", incident_id)
        return "disabled"

    incident = get_incident_detail(incident_id)
    skip_reason = _get_incident_skip_reason(incident_id, incident)
    if skip_reason:
        return skip_reason

    logger.info(
        "Attempting to acquire incident email notification lease incident_id=%s lease_owner=%s",
        incident_id,
        lease_owner,
    )
    if not acquire_incident_email_notification_lease(
        incident_id, lease_owner, config.EMAIL_NOTIFICATION_LEASE_SECONDS
    ):
        logger.info(
            "Incident email notification already processed or lease still active incident_id=%s "
            "lease_owner=%s",
            incident_id,
            lease_owner,
        )
        return "already_processed"

    try:
        logger.info(
            "Acquired incident email notification lease incident_id=%s lease_owner=%s",
            incident_id,
            lease_owner,
        )
        return _process_leased_incident_email_notification(incident_id, lease_owner, config=config)
    except Exception:
        release_incident_email_notification_lease(incident_id, lease_owner)
        logger.exception(
            "Released incident email notification lease after failure incident_id=%s lease_owner=%s",
            incident_id,
            lease_owner,
        )
        raise
