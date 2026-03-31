class OrchestratorError(Exception):
    status_code = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class ScenarioValidationError(OrchestratorError):
    status_code = 400


class CapabilityMismatchError(OrchestratorError):
    status_code = 400


class UnsupportedFaultError(OrchestratorError):
    status_code = 400


class BaselineStateError(OrchestratorError):
    status_code = 409


class AlertTimeoutError(OrchestratorError):
    status_code = 504


class AlertFireTimeoutError(AlertTimeoutError):
    status_code = 504


class AlertClearTimeoutError(AlertTimeoutError):
    status_code = 504


class CleanupError(OrchestratorError):
    status_code = 500
