import React, { useEffect, useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  ExternalLink,
  KeyRound,
  Loader2,
  Lock,
  Mail,
  RefreshCw,
  Shield,
  User,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { isCognitoConfigured } from '../../config/cognito';
import { GharWiseLogo, WarmHomeBannerIllustration } from '../common/Illustrations';
import { StatusBadge } from '../common/StatusBadge';

type AuthView = 'signin' | 'signup' | 'verify';

export const AuthOnboarding: React.FC = () => {
  const {
    authError,
    pendingVerificationEmail,
    setPendingVerificationEmail,
    clearAuthError,
    loginWithPassword,
    loginWithHostedUI,
    registerAccount,
    verifyEmailCode,
    resendVerificationCode,
  } = useAuth();

  const [view, setView] = useState<AuthView>(pendingVerificationEmail ? 'verify' : 'signin');
  const [submitting, setSubmitting] = useState(false);
  const [resending, setResending] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Sign-in form
  const [loginEmail, setLoginEmail] = useState('');
  const [loginPassword, setLoginPassword] = useState('');

  // Sign-up form
  const [fullName, setFullName] = useState('');
  const [signupEmail, setSignupEmail] = useState('');
  const [signupPassword, setSignupPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');

  // Verification form
  const [verifyEmail, setVerifyEmail] = useState(pendingVerificationEmail || '');
  const [verificationCode, setVerificationCode] = useState('');

  useEffect(() => {
    if (pendingVerificationEmail) {
      setVerifyEmail(pendingVerificationEmail);
      setView('verify');
    }
  }, [pendingVerificationEmail]);

  const switchView = (next: AuthView) => {
    setView(next);
    setLocalError(null);
    setNotice(null);
    clearAuthError();
  };

  const handleSignIn = async (e: React.FormEvent) => {
    e.preventDefault();
    setLocalError(null);
    setNotice(null);
    if (!loginEmail.trim() || !loginPassword) {
      setLocalError('Please enter your email address and password.');
      return;
    }
    setSubmitting(true);
    try {
      const res = await loginWithPassword(loginEmail, loginPassword);
      if (res.requiresVerification) {
        setVerifyEmail(loginEmail.trim().toLowerCase());
        setView('verify');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleSignUp = async (e: React.FormEvent) => {
    e.preventDefault();
    setLocalError(null);
    setNotice(null);
    if (!fullName.trim() || !signupEmail.trim() || !signupPassword) {
      setLocalError('Please fill in your name, email address, and password.');
      return;
    }
    if (signupPassword !== confirmPassword) {
      setLocalError('Passwords do not match.');
      return;
    }
    setSubmitting(true);
    try {
      const res = await registerAccount({
        name: fullName,
        email: signupEmail,
        password: signupPassword,
      });
      if (res.ok && res.requiresVerification) {
        const normalizedEmail = signupEmail.trim().toLowerCase();
        setVerifyEmail(normalizedEmail);
        setNotice(`Verification code sent to ${normalizedEmail}. Enter it below to activate your account.`);
        setView('verify');
      } else if (res.ok) {
        setNotice('Account created! You can now sign in.');
        setLoginEmail(signupEmail.trim().toLowerCase());
        setView('signin');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    setLocalError(null);
    setNotice(null);
    if (!verifyEmail.trim() || !verificationCode.trim()) {
      setLocalError('Please enter both your email address and verification code.');
      return;
    }
    setSubmitting(true);
    try {
      const res = await verifyEmailCode({
        email: verifyEmail,
        code: verificationCode,
      });
      if (res.ok) {
        setLoginEmail(verifyEmail.trim().toLowerCase());
        setVerificationCode('');
        setNotice('Email verified! Sign in with your email and password.');
        setView('signin');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleResendCode = async () => {
    setLocalError(null);
    setNotice(null);
    if (!verifyEmail.trim()) {
      setLocalError('Enter your email address first to resend the verification code.');
      return;
    }
    setResending(true);
    try {
      const res = await resendVerificationCode(verifyEmail);
      if (res.ok) {
        setNotice(`A fresh verification code was sent to ${verifyEmail.trim().toLowerCase()}.`);
      }
    } finally {
      setResending(false);
    }
  };

  const handleHostedSignIn = async () => {
    setLocalError(null);
    setNotice(null);
    setSubmitting(true);
    try {
      await loginWithHostedUI();
    } finally {
      setSubmitting(false);
    }
  };

  const displayedError = localError || authError;

  return (
    <div className="min-h-screen bg-[#FAF7EF] flex flex-col justify-center py-10 px-4 sm:px-6 lg:px-8">
      <div className="max-w-5xl w-full mx-auto grid lg:grid-cols-12 gap-8 items-center">
        {/* Brand & Value Pitch */}
        <div className="lg:col-span-6 space-y-6">
          <GharWiseLogo />
          <div className="space-y-3">
            <StatusBadge
              label={
                isCognitoConfigured
                  ? 'Amazon Cognito Protected • PKCE Enabled'
                  : 'Cognito Configuration Required'
              }
              tone={isCognitoConfigured ? 'green' : 'amber'}
              dot
            />
            <h1 className="text-3xl sm:text-4xl font-extrabold text-[#1E2B24] tracking-tight leading-tight">
              An intelligent family coordinator for calmer, happier homes.
            </h1>
            <p className="text-sm sm:text-base text-[#54645B] leading-relaxed">
              Sign in to access your household&apos;s schedules, errands, groceries, bills, and
              AI Family Coordinator. Every session is authenticated through Amazon Cognito.
            </p>
          </div>

          <div className="rounded-2xl bg-[#E8F3EC] border border-[#CBE2D3] p-5 flex items-center justify-between gap-4">
            <div className="space-y-1.5">
              <p className="text-xs font-bold uppercase tracking-wider text-[#236B45]">
                Verified Household Security
              </p>
              <p className="text-xs text-[#395344] leading-relaxed">
                Protected by Amazon Cognito User Pools with Authorization Code Grant (PKCE) and
                email verification.
              </p>
            </div>
            <WarmHomeBannerIllustration />
          </div>
        </div>

        {/* Auth Card */}
        <div className="lg:col-span-6 bg-[#FDFCF9] rounded-3xl border border-[#E5DEC9] shadow-soft p-6 sm:p-8">
          <div className="grid grid-cols-3 gap-1.5 p-1 rounded-2xl bg-[#F3EDE0] mb-6">
            <button
              type="button"
              onClick={() => switchView('signin')}
              className={`py-2 px-3 rounded-xl text-xs font-bold transition-all ${
                view === 'signin' ? 'bg-white text-[#236B45] shadow-sm' : 'text-[#5D6C63]'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => switchView('signup')}
              className={`py-2 px-3 rounded-xl text-xs font-bold transition-all ${
                view === 'signup' ? 'bg-white text-[#236B45] shadow-sm' : 'text-[#5D6C63]'
              }`}
            >
              Create Account
            </button>
            <button
              type="button"
              onClick={() => switchView('verify')}
              className={`py-2 px-3 rounded-xl text-xs font-bold transition-all ${
                view === 'verify' ? 'bg-white text-[#236B45] shadow-sm' : 'text-[#5D6C63]'
              }`}
            >
              Verify Email
            </button>
          </div>

          {displayedError && (
            <div className="mb-4 px-4 py-2.5 rounded-xl bg-[#FCEBE7] border border-[#F4CBC3] text-xs font-semibold text-[#B2432F]">
              {displayedError}
            </div>
          )}

          {notice && (
            <div className="mb-4 px-4 py-2.5 rounded-xl bg-[#E6F2EA] border border-[#C6DFCD] text-xs font-semibold text-[#1D5C3B] flex items-start gap-2">
              <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{notice}</span>
            </div>
          )}

          {view === 'signin' && (
            <div className="space-y-4">
              <div>
                <h2 className="text-lg font-bold text-[#1E2B24]">Sign in to GharWise</h2>
                <p className="text-xs text-[#6A7970] mt-0.5">
                  Use your verified email and password, or continue via Cognito Hosted UI.
                </p>
              </div>

              <form onSubmit={handleSignIn} className="space-y-3.5">
                <div>
                  <label className="block text-xs font-semibold text-[#415047] mb-1">
                    Email Address
                  </label>
                  <div className="relative">
                    <Mail className="h-4 w-4 text-[#78877D] absolute left-3.5 top-3" />
                    <input
                      type="email"
                      autoComplete="email"
                      required
                      placeholder="you@example.com"
                      value={loginEmail}
                      onChange={(e) => setLoginEmail(e.target.value)}
                      className="w-full pl-10 pr-3.5 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[#415047] mb-1">
                    Password
                  </label>
                  <div className="relative">
                    <Lock className="h-4 w-4 text-[#78877D] absolute left-3.5 top-3" />
                    <input
                      type="password"
                      autoComplete="current-password"
                      required
                      placeholder="Enter your password"
                      value={loginPassword}
                      onChange={(e) => setLoginPassword(e.target.value)}
                      className="w-full pl-10 pr-3.5 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
                    />
                  </div>
                </div>

                <button
                  type="submit"
                  disabled={submitting || !isCognitoConfigured}
                  className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-[#236B45] text-white text-sm font-bold hover:bg-[#1C5537] disabled:opacity-50 transition-colors"
                >
                  {submitting ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <ArrowRight className="h-4 w-4" />
                  )}
                  {submitting ? 'Signing in...' : 'Sign In'}
                </button>
              </form>

              <div className="relative py-1">
                <div className="absolute inset-0 flex items-center">
                  <div className="w-full border-t border-[#EFE9D8]" />
                </div>
                <div className="relative flex justify-center text-[11px]">
                  <span className="bg-[#FDFCF9] px-2.5 text-[#78877D] font-medium">
                    or OAuth 2.0 PKCE
                  </span>
                </div>
              </div>

              <button
                type="button"
                disabled={submitting || !isCognitoConfigured}
                onClick={handleHostedSignIn}
                className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-white border border-[#D8CEB8] text-[#1E2B24] text-xs font-bold hover:bg-[#FAF7EF] disabled:opacity-50 transition-colors"
              >
                <ExternalLink className="h-4 w-4 text-[#236B45]" />
                Continue with Cognito Hosted UI
              </button>
            </div>
          )}

          {view === 'signup' && (
            <form onSubmit={handleSignUp} className="space-y-3.5">
              <div>
                <h2 className="text-lg font-bold text-[#1E2B24]">Create your GharWise account</h2>
                <p className="text-xs text-[#6A7970] mt-0.5">
                  We&apos;ll send a verification code to confirm your email address.
                </p>
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#415047] mb-1">Full Name</label>
                <div className="relative">
                  <User className="h-4 w-4 text-[#78877D] absolute left-3.5 top-3" />
                  <input
                    type="text"
                    autoComplete="name"
                    required
                    placeholder="e.g. Adwaitha Sharma"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    className="w-full pl-10 pr-3.5 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#415047] mb-1">
                  Email Address
                </label>
                <div className="relative">
                  <Mail className="h-4 w-4 text-[#78877D] absolute left-3.5 top-3" />
                  <input
                    type="email"
                    autoComplete="email"
                    required
                    placeholder="you@example.com"
                    value={signupEmail}
                    onChange={(e) => setSignupEmail(e.target.value)}
                    className="w-full pl-10 pr-3.5 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-[#415047] mb-1">
                    Password
                  </label>
                  <input
                    type="password"
                    autoComplete="new-password"
                    required
                    placeholder="Min 8 chars, mixed"
                    value={signupPassword}
                    onChange={(e) => setSignupPassword(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-[#415047] mb-1">
                    Confirm Password
                  </label>
                  <input
                    type="password"
                    autoComplete="new-password"
                    required
                    placeholder="Repeat password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={submitting || !isCognitoConfigured}
                className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-[#236B45] text-white text-sm font-bold hover:bg-[#1C5537] disabled:opacity-50 transition-colors"
              >
                {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
                {submitting ? 'Creating Account...' : 'Create Account'}
              </button>
            </form>
          )}

          {view === 'verify' && (
            <form onSubmit={handleVerify} className="space-y-3.5">
              <div>
                <h2 className="text-lg font-bold text-[#1E2B24]">Verify your email</h2>
                <p className="text-xs text-[#6A7970] mt-0.5">
                  Enter the confirmation code sent by Amazon Cognito to your email address.
                </p>
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#415047] mb-1">
                  Email Address
                </label>
                <input
                  type="email"
                  required
                  placeholder="you@example.com"
                  value={verifyEmail}
                  onChange={(e) => {
                    setVerifyEmail(e.target.value);
                    setPendingVerificationEmail(e.target.value);
                  }}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#415047] mb-1">
                  Verification Code
                </label>
                <div className="relative">
                  <KeyRound className="h-4 w-4 text-[#78877D] absolute left-3.5 top-3" />
                  <input
                    type="text"
                    inputMode="numeric"
                    required
                    placeholder="6-digit code"
                    value={verificationCode}
                    onChange={(e) => setVerificationCode(e.target.value)}
                    className="w-full pl-10 pr-3.5 py-2.5 rounded-xl border border-[#DDD5C2] bg-white text-sm font-mono tracking-widest focus:outline-none focus:ring-2 focus:ring-[#236B45]/25 focus:border-[#236B45]"
                  />
                </div>
              </div>

              <div className="flex flex-col sm:flex-row gap-2.5">
                <button
                  type="submit"
                  disabled={submitting || !isCognitoConfigured}
                  className="flex-1 inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-[#236B45] text-white text-sm font-bold hover:bg-[#1C5537] disabled:opacity-50 transition-colors"
                >
                  {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
                  {submitting ? 'Verifying...' : 'Verify Email'}
                </button>
                <button
                  type="button"
                  disabled={resending || !isCognitoConfigured}
                  onClick={handleResendCode}
                  className="inline-flex items-center justify-center gap-1.5 py-2.5 px-4 rounded-xl border border-[#DDD5C2] bg-white text-xs font-bold text-[#2F3E35] hover:bg-[#FAF7EF] disabled:opacity-50"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${resending ? 'animate-spin' : ''}`} />
                  Resend Code
                </button>
              </div>
            </form>
          )}

          <div className="mt-6 pt-4 border-t border-[#EFE9D8] flex items-center gap-2 text-[11px] text-[#6A7970]">
            <Shield className="h-3.5 w-3.5 text-[#236B45] shrink-0" />
            <span>
              Authenticated with AWS Cognito (ap-south-1). Tokens are managed securely by AWS Amplify
              and never displayed in the interface.
            </span>
          </div>
        </div>
      </div>
    </div>
  );
};
