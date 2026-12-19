import { Amplify } from 'aws-amplify';
import 'aws-amplify/auth/enable-oauth-listener';

type OAuthScope = 'email' | 'openid' | 'phone' | 'profile' | 'aws.cognito.signin.user.admin';

const env = (import.meta as unknown as { env?: Record<string, string | undefined> }).env ?? {};

function normalizeCognitoDomain(rawDomain: string): string {
  return rawDomain.trim().replace(/^https?:\/\//i, '').replace(/\/+$/, '');
}

function parseScopes(rawScopes: string): OAuthScope[] {
  const parts = rawScopes
    .split(/[\s,]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  return (parts.length > 0 ? parts : ['openid', 'email', 'profile']) as OAuthScope[];
}

export const cognitoConfig = {
  region: env.VITE_AWS_REGION || 'ap-south-1',
  userPoolId: env.VITE_COGNITO_USER_POOL_ID || 'ap-south-1_zxqdawfRE',
  userPoolClientId: env.VITE_COGNITO_APP_CLIENT_ID || '3rgo95qfve9pj16tdidqgb9e5i',
  domain: normalizeCognitoDomain(
    env.VITE_COGNITO_DOMAIN || 'https://ap-south-1zxqdawfre.auth.ap-south-1.amazoncognito.com'
  ),
  redirectSignIn: env.VITE_COGNITO_REDIRECT_SIGN_IN || 'http://localhost:5173/',
  redirectSignOut: env.VITE_COGNITO_REDIRECT_SIGN_OUT || 'http://localhost:5173/',
  scopes: parseScopes(env.VITE_COGNITO_SCOPES || 'openid email profile'),
};

export const isCognitoConfigured = Boolean(
  cognitoConfig.userPoolId && cognitoConfig.userPoolClientId && cognitoConfig.domain
);

let configured = false;

export function configureAmplifyAuth(): void {
  if (configured || !isCognitoConfigured) return;

  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId: cognitoConfig.userPoolId,
        userPoolClientId: cognitoConfig.userPoolClientId,
        signUpVerificationMethod: 'code',
        loginWith: {
          email: true,
          oauth: {
            domain: cognitoConfig.domain,
            scopes: cognitoConfig.scopes,
            redirectSignIn: [cognitoConfig.redirectSignIn],
            redirectSignOut: [cognitoConfig.redirectSignOut],
            responseType: 'code',
          },
        },
      },
    },
  });

  configured = true;
}

configureAmplifyAuth();
