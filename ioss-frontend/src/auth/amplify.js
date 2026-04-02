import { Amplify } from 'aws-amplify'
import { cognitoConfig, hasCognitoConfig } from '../config/runtimeConfig'

let isConfigured = false

export function configureAmplify() {
  if (isConfigured || !hasCognitoConfig) {
    return hasCognitoConfig
  }

  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId: cognitoConfig.userPoolId,
        userPoolClientId: cognitoConfig.userPoolClientId,
        loginWith: {
          oauth: {
            domain: cognitoConfig.domain,
            scopes: ['openid', 'email', 'profile'],
            redirectSignIn: [window.location.origin + '/'],
            redirectSignOut: [window.location.origin + '/'],
            responseType: 'code',
            providers: ['Google'],
          },
        },
      },
    },
  })

  isConfigured = true
  return true
}
