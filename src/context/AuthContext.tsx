import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import {
  confirmSignUp,
  fetchAuthSession,
  fetchUserAttributes,
  getCurrentUser,
  resendSignUpCode,
  signIn,
  signInWithRedirect,
  signOut,
  signUp,
  updateUserAttributes,
} from 'aws-amplify/auth';
import { Hub } from 'aws-amplify/utils';
import { isCognitoConfigured } from '../config/cognito';

export type AuthStatus = 'loading' | 'authenticated' | 'unauthenticated';

export interface AuthenticatedCognitoUser {
  userId: string;
  username: string;
  name: string;
  email: string;
  emailVerified: boolean;
}

interface SignUpParams {
  name: string;
  email: string;
  password: string;
}

interface VerifyCodeParams {
  email: string;
  code: string;
}

interface AuthActionResult {
  ok: boolean;
  requiresVerification?: boolean;
  error?: string;
}

interface AuthContextValue {
  authStatus: AuthStatus;
  authUser: AuthenticatedCognitoUser | null;
  authError: string | null;
  pendingVerificationEmail: string | null;
  setPendingVerificationEmail: (email: string | null) => void;
  clearAuthError: () => void;
  loginWithPassword: (email: string, password: string) => Promise<AuthActionResult>;
  loginWithHostedUI: () => Promise<void>;
  registerAccount: (params: SignUpParams) => Promise<AuthActionResult>;
  verifyEmailCode: (params: VerifyCodeParams) => Promise<AuthActionResult>;
  resendVerificationCode: (email: string) => Promise<AuthActionResult>;
  logout: () => Promise<void>;
  refreshSession: () => Promise<void>;
  updateDisplayName: (name: string) => Promise<AuthActionResult>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function formatAuthError(err: unknown): string {
  const e = err as { name?: string; message?: string };
  const name = e?.name || '';
  const msg = e?.message || '';

  switch (name) {
    case 'UserNotConfirmedException':
      return 'Your email address is not verified yet. Enter the verification code sent to your email.';
    case 'NotAuthorizedException':
      return 'Incorrect email or password, or your session has expired. Please sign in again.';
    case 'UserNotFoundException':
      return 'No account was found for that email address.';
    case 'UsernameExistsException':
      return 'An account with this email address already exists. Try signing in instead.';
    case 'InvalidPasswordException':
      return 'Password does not meet your Cognito password policy requirements.';
    case 'CodeMismatchException':
      return 'The verification code is incorrect. Please check your inbox and try again.';
    case 'ExpiredCodeException':
      return 'That verification code has expired. Request a new code and try again.';
    case 'LimitExceededException':
    case 'TooManyRequestsException':
      return 'Too many attempts. Please wait a moment before trying again.';
    case 'InvalidParameterException':
      return msg || 'Please check the entered email, password, or code format.';
    case 'UserUnAuthenticatedException':
      return 'Your session is no longer active. Please sign in.';
    default:
      return msg || 'Authentication failed. Please try again.';
  }
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [authStatus, setAuthStatus] = useState<AuthStatus>('loading');
  const [authUser, setAuthUser] = useState<AuthenticatedCognitoUser | null>(null);
  const [authError, setAuthError] = useState<string | null>(null);
  const [pendingVerificationEmail, setPendingVerificationEmail] = useState<string | null>(null);

  const clearAuthError = useCallback(() => setAuthError(null), []);

  const loadAuthenticatedUser = useCallback(async (hadActiveUser = false) => {
    if (!isCognitoConfigured) {
      setAuthUser(null);
      setAuthStatus('unauthenticated');
      setAuthError('Amazon Cognito configuration is missing.');
      return;
    }

    try {
      const current = await getCurrentUser();
      const session = await fetchAuthSession();

      // Verify a valid session exists without logging or exposing tokens
      if (!session.tokens?.idToken && !session.tokens?.accessToken) {
        setAuthUser(null);
        setAuthStatus('unauthenticated');
        if (hadActiveUser) {
          setAuthError('Your session has expired. Please sign in again.');
        }
        return;
      }

      let attrs: Record<string, string | undefined> = {};
      try {
        attrs = await fetchUserAttributes();
      } catch {
        // Fallback to non-sensitive standard claims on idToken payload if attribute call fails
        const payload = session.tokens?.idToken?.payload ?? {};
        attrs = {
          email: typeof payload.email === 'string' ? payload.email : undefined,
          name: typeof payload.name === 'string' ? payload.name : undefined,
          email_verified:
            typeof payload.email_verified === 'boolean'
              ? String(payload.email_verified)
              : undefined,
        };
      }

      const email =
        attrs.email ||
        current.signInDetails?.loginId ||
        '';
      const fallbackName = email ? email.split('@')[0] : current.username;
      const displayName = (attrs.name || '').trim() || fallbackName || 'GharWise Member';

      setAuthUser({
        userId: current.userId,
        username: current.username,
        name: displayName,
        email,
        emailVerified: attrs.email_verified === 'true',
      });
      setAuthError(null);
      setAuthStatus('authenticated');
    } catch {
      setAuthUser(null);
      setAuthStatus('unauthenticated');
      if (hadActiveUser) {
        setAuthError('Your session has expired. Please sign in again.');
      }
    }
  }, []);

  useEffect(() => {
    loadAuthenticatedUser(false);

    const unsubscribe = Hub.listen('auth', ({ payload }) => {
      switch (payload.event) {
        case 'signedIn':
        case 'signInWithRedirect':
        case 'tokenRefresh':
          loadAuthenticatedUser(false);
          break;
        case 'signedOut':
          setAuthUser(null);
          setAuthStatus('unauthenticated');
          break;
        case 'tokenRefresh_failure':
          setAuthUser(null);
          setAuthStatus('unauthenticated');
          setAuthError('Your session expired. Please sign in again.');
          break;
        case 'signInWithRedirect_failure':
          setAuthUser(null);
          setAuthStatus('unauthenticated');
          setAuthError('Cognito sign-in redirect did not complete. Please try again.');
          break;
        default:
          break;
      }
    });

    return () => unsubscribe();
  }, [loadAuthenticatedUser]);

  const loginWithPassword = async (
    email: string,
    password: string
  ): Promise<AuthActionResult> => {
    setAuthError(null);
    const trimmedEmail = email.trim().toLowerCase();
    try {
      const result = await signIn({
        username: trimmedEmail,
        password,
      });

      if (result.isSignedIn) {
        await loadAuthenticatedUser(false);
        return { ok: true };
      }

      if (result.nextStep?.signInStep === 'CONFIRM_SIGN_UP') {
        setPendingVerificationEmail(trimmedEmail);
        const msg = 'Please verify your email address using the code sent to your inbox.';
        setAuthError(msg);
        return { ok: false, requiresVerification: true, error: msg };
      }

      const stepMsg = `Additional sign-in step required: ${result.nextStep?.signInStep || 'unknown'}.`;
      setAuthError(stepMsg);
      return { ok: false, error: stepMsg };
    } catch (err) {
      const msg = formatAuthError(err);
      if ((err as { name?: string })?.name === 'UserNotConfirmedException') {
        setPendingVerificationEmail(trimmedEmail);
        setAuthError(msg);
        return { ok: false, requiresVerification: true, error: msg };
      }
      setAuthError(msg);
      return { ok: false, error: msg };
    }
  };

  const loginWithHostedUI = async (): Promise<void> => {
    setAuthError(null);
    try {
      await signInWithRedirect();
    } catch (err) {
      setAuthError(formatAuthError(err));
    }
  };

  const registerAccount = async ({
    name,
    email,
    password,
  }: SignUpParams): Promise<AuthActionResult> => {
    setAuthError(null);
    const trimmedEmail = email.trim().toLowerCase();
    const trimmedName = name.trim();
    try {
      const result = await signUp({
        username: trimmedEmail,
        password,
        options: {
          userAttributes: {
            email: trimmedEmail,
            name: trimmedName,
          },
          autoSignIn: false,
        },
      });

      if (result.isSignUpComplete) {
        return { ok: true };
      }

      setPendingVerificationEmail(trimmedEmail);
      return { ok: true, requiresVerification: true };
    } catch (err) {
      const msg = formatAuthError(err);
      setAuthError(msg);
      return { ok: false, error: msg };
    }
  };

  const verifyEmailCode = async ({
    email,
    code,
  }: VerifyCodeParams): Promise<AuthActionResult> => {
    setAuthError(null);
    const trimmedEmail = email.trim().toLowerCase();
    try {
      await confirmSignUp({
        username: trimmedEmail,
        confirmationCode: code.trim(),
      });
      setPendingVerificationEmail(null);
      return { ok: true };
    } catch (err) {
      const msg = formatAuthError(err);
      setAuthError(msg);
      return { ok: false, error: msg };
    }
  };

  const resendVerificationCode = async (email: string): Promise<AuthActionResult> => {
    setAuthError(null);
    const trimmedEmail = email.trim().toLowerCase();
    try {
      await resendSignUpCode({ username: trimmedEmail });
      return { ok: true };
    } catch (err) {
      const msg = formatAuthError(err);
      setAuthError(msg);
      return { ok: false, error: msg };
    }
  };

  const logout = async (): Promise<void> => {
    setAuthError(null);
    try {
      await signOut();
    } catch {
      // Ensure local state resets even if global sign-out request fails
    } finally {
      setAuthUser(null);
      setPendingVerificationEmail(null);
      setAuthStatus('unauthenticated');
    }
  };

  const refreshSession = useCallback(async () => {
    await loadAuthenticatedUser(authStatus === 'authenticated');
  }, [authStatus, loadAuthenticatedUser]);

  const updateDisplayName = async (name: string): Promise<AuthActionResult> => {
    const trimmedName = name.trim();
    if (!trimmedName || trimmedName.length > 80) {
      return { ok: false, error: 'Name must be 1 to 80 characters.' };
    }
    try {
      await updateUserAttributes({ userAttributes: { name: trimmedName } });
      await loadAuthenticatedUser(true);
      return { ok: true };
    } catch (err) {
      return { ok: false, error: formatAuthError(err) };
    }
  };

  return (
    <AuthContext.Provider
      value={{
        authStatus,
        authUser,
        authError,
        pendingVerificationEmail,
        setPendingVerificationEmail,
        clearAuthError,
        loginWithPassword,
        loginWithHostedUI,
        registerAccount,
        verifyEmailCode,
        resendVerificationCode,
        logout,
        refreshSession,
        updateDisplayName,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
