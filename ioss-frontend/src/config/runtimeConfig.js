const runtimeConfig = window.APP_CONFIG || {}

export const API_BASE_URL =
  runtimeConfig.API_BASE_URL || import.meta.env.VITE_API_BASE_URL || ''

export const GRAFANA_BASE_URL =
  runtimeConfig.GRAFANA_BASE_URL || import.meta.env.VITE_GRAFANA_BASE_URL || ''

export const cognitoConfig = {
  region:
    runtimeConfig.COGNITO_REGION || import.meta.env.VITE_COGNITO_REGION || '',
  userPoolId:
    runtimeConfig.COGNITO_USER_POOL_ID ||
    import.meta.env.VITE_COGNITO_USER_POOL_ID ||
    '',
  userPoolClientId:
    runtimeConfig.COGNITO_USER_POOL_CLIENT_ID ||
    import.meta.env.VITE_COGNITO_USER_POOL_CLIENT_ID ||
    '',
  domain:
    runtimeConfig.COGNITO_DOMAIN || import.meta.env.VITE_COGNITO_DOMAIN || '',
}

export const hasCognitoConfig = Object.values(cognitoConfig).every(Boolean)
