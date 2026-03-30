from unittest.mock import mock_open, patch

from typer.testing import CliRunner

from cli import app

runner = CliRunner()


@patch("cli.yaml.safe_load")
@patch("builtins.open", new_callable=mock_open)
@patch("cli.httpx.post")
@patch("cli.stream_events")
def test_cli_trigger_without_overrides(mock_stream, mock_post, mock_file, mock_yaml, caplog):
    caplog.set_level("INFO")
    # Setup mock scenario
    mock_yaml.return_value = {
        "name": "test-scenario",
        "sla_seconds": 60,
        "fault": {"parameters": {"image": "old"}},
    }

    # Mock HTTP responses
    mock_post.return_value.status_code = 200
    mock_post.return_value.json.return_value = {"id": "1234"}

    result = runner.invoke(app, ["trigger", "fake.yaml"])

    assert result.exit_code == 0
    assert "Triggering scenario 'test-scenario'..." in caplog.text

    # Verify post payload
    mock_post.assert_called_once()
    posted_json = mock_post.call_args[1]["json"]
    assert posted_json["sla_seconds"] == 60


@patch("cli.yaml.safe_load")
@patch("builtins.open", new_callable=mock_open)
@patch("cli.httpx.post")
@patch("cli.stream_events")
def test_cli_trigger_with_overrides(mock_stream, mock_post, mock_file, mock_yaml, caplog):
    caplog.set_level("INFO")
    mock_yaml.return_value = {
        "name": "test-scenario",
        "sla_seconds": 60,
        "fault": {"parameters": {"image": "old"}},
    }

    mock_post.return_value.status_code = 200
    mock_post.return_value.json.return_value = {"id": "1234"}

    # Override sla_seconds to 120 and fault.parameters.image to 'new'
    result = runner.invoke(
        app,
        [
            "trigger",
            "fake.yaml",
            "sla_seconds=120",
            "fault.parameters.image=new",
            "target.namespace=custom",
        ],
    )

    assert result.exit_code == 0
    assert "Overrode 'sla_seconds' = 120" in caplog.text
    assert "Overrode 'fault.parameters.image' = new" in caplog.text
    assert "Overrode 'target.namespace' = custom" in caplog.text

    mock_post.assert_called_once()
    posted_json = mock_post.call_args[1]["json"]

    # Assert nested overrides were typed correctly
    assert posted_json["sla_seconds"] == 120  # Typed as int
    assert posted_json["fault"]["parameters"]["image"] == "new"
    assert posted_json["target"]["namespace"] == "custom"


@patch("cli.yaml.safe_load")
@patch("builtins.open", new_callable=mock_open)
@patch("cli.httpx.post")
@patch("cli.stream_events")
def test_cli_trigger_type_inference(mock_stream, mock_post, mock_file, mock_yaml):
    mock_yaml.return_value = {}
    mock_post.return_value.status_code = 200
    mock_post.return_value.json.return_value = {"id": "123"}

    result = runner.invoke(
        app, ["trigger", "fake.yaml", "is_active=true", "is_deleted=FALSE", "count=42", "name=test"]
    )

    assert result.exit_code == 0
    posted_json = mock_post.call_args[1]["json"]

    assert posted_json["is_active"] is True
    assert posted_json["is_deleted"] is False
    assert posted_json["count"] == 42
    assert posted_json["name"] == "test"
