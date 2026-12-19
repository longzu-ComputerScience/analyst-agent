import { useRef, useState, type FormEvent } from 'react';
import { Navigate } from 'react-router-dom';
import {
  ArrowRight,
  BadgeCheck,
  CheckCircle2,
  ChevronDown,
  CircleAlert,
  Eye,
  EyeOff,
  LoaderCircle,
  LockKeyhole,
  Mail,
  ShieldCheck,
} from 'lucide-react';
import { useAuth } from '../../app/auth';
import { errorMessage } from '../../api/client';
import type { DemoUser } from '../../api/contracts';
import { presetCredentials } from './demoCredentials';
import { BrandMark } from '../../components/BrandMark';

type Feedback = { tone: 'info' | 'error'; message: string } | null;

export function LoginPage() {
  const { user, users, loading, error, login, retry } = useAuth();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [presetsOpen, setPresetsOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [invalid, setInvalid] = useState({ username: false, password: false });
  const usernameRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);
  const pendingRef = useRef(false);

  if (user) return <Navigate to="/chat" replace />;

  function fillAccount(account: DemoUser) {
    const credentials = presetCredentials(account);
    setUsername(credentials.username);
    setPassword(credentials.password);
    setShowPassword(false);
    setInvalid({ username: false, password: false });
    setFeedback({
      tone: 'info',
      message: credentials.password
        ? `Đã điền tài khoản và mật khẩu mẫu: ${credentials.username}. Bấm Đăng nhập để tiếp tục.`
        : `Đã điền tài khoản: ${credentials.username}. Vui lòng nhập mật khẩu của bạn.`,
    });
    passwordRef.current?.focus();
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pendingRef.current) return;
    const missing = { username: !username.trim(), password: !password };
    setInvalid(missing);
    if (missing.username || missing.password) {
      setFeedback({ tone: 'error', message: 'Vui lòng nhập đầy đủ tài khoản và mật khẩu.' });
      (missing.username ? usernameRef : passwordRef).current?.focus();
      return;
    }
    pendingRef.current = true;
    setSubmitting(true);
    setFeedback(null);
    try {
      await login({ username: username.trim(), password });
      setPassword('');
    } catch (cause) {
      setFeedback({ tone: 'error', message: errorMessage(cause) });
    } finally {
      pendingRef.current = false;
      setSubmitting(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-card" aria-labelledby="login-title">
        <header className="login-heading">
          <div className="login-brand">
            <BrandMark className="login-brand-icon" />
            <div className="login-brand-name">
              <strong>Việt Kết</strong>
              <span>Analytics</span>
            </div>
          </div>
          <h1 id="login-title">Đăng nhập</h1>
          <p>Sử dụng tài khoản nội bộ được cấp</p>
        </header>

        <form className="login-form" onSubmit={submit} noValidate aria-busy={submitting}>
          <div className="login-field">
            <div className="login-label-row">
              <label htmlFor="usernameInput">Tài khoản</label>
              <span>Bắt buộc</span>
            </div>
            <div className="login-input-wrap">
              <Mail className="login-input-icon" size={18} aria-hidden="true" />
              <input
                ref={usernameRef}
                id="usernameInput"
                name="username"
                type="text"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                placeholder="VD: trang.nguyen@vietket.vn"
                required
                disabled={submitting}
                value={username}
                aria-invalid={invalid.username}
                aria-describedby={feedback ? 'loginFeedback' : undefined}
                onChange={(event) => {
                  setUsername(event.target.value);
                  setInvalid((value) => ({ ...value, username: false }));
                  setFeedback(null);
                }}
              />
            </div>
          </div>

          <div className="login-field">
            <div className="login-label-row">
              <label htmlFor="passwordInput">Mật khẩu</label>
              <button
                type="button"
                className="login-text-button"
                disabled={submitting}
                onClick={() =>
                  setFeedback({
                    tone: 'info',
                    message:
                      'Vui lòng liên hệ quản trị viên để được cấp lại mật khẩu tài khoản nội bộ.',
                  })
                }
              >
                Quên mật khẩu?
              </button>
            </div>
            <div className="login-input-wrap login-password-wrap">
              <LockKeyhole className="login-input-icon" size={18} aria-hidden="true" />
              <input
                ref={passwordRef}
                id="passwordInput"
                name="password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                placeholder="••••••••"
                required
                disabled={submitting}
                value={password}
                aria-invalid={invalid.password}
                aria-describedby={feedback ? 'loginFeedback' : undefined}
                onChange={(event) => {
                  setPassword(event.target.value);
                  setInvalid((value) => ({ ...value, password: false }));
                  setFeedback(null);
                }}
              />
              <button
                type="button"
                className="login-password-toggle"
                aria-label={showPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                aria-pressed={showPassword}
                aria-controls="passwordInput"
                disabled={submitting}
                onClick={() => setShowPassword((value) => !value)}
              >
                {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
              </button>
            </div>
          </div>

          {feedback && (
            <div
              id="loginFeedback"
              className={`login-feedback login-feedback-${feedback.tone}`}
              role={feedback.tone === 'error' ? 'alert' : 'status'}
            >
              {feedback.tone === 'error' ? <CircleAlert size={16} /> : <CheckCircle2 size={16} />}
              <span>{feedback.message}</span>
            </div>
          )}

          <button className="login-submit" type="submit" disabled={submitting}>
            <span>{submitting ? 'Đang xác thực...' : 'Đăng nhập'}</span>
            {submitting && <LoaderCircle size={16} className="animate-spin" aria-hidden="true" />}
          </button>
        </form>

        <div className="login-presets">
          <button
            type="button"
            className="login-presets-toggle"
            aria-expanded={presetsOpen}
            aria-controls="presetListContainer"
            onClick={() => setPresetsOpen((value) => !value)}
          >
            <span className="login-presets-title">
              <BadgeCheck size={18} aria-hidden="true" />
              <span>Tài khoản có sẵn</span>
            </span>
            <span className="login-presets-action">
              {presetsOpen ? 'Thu gọn' : 'Xem danh sách'}
              <ChevronDown size={16} className={presetsOpen ? 'is-open' : ''} aria-hidden="true" />
            </span>
          </button>
          <div id="presetListContainer" className="login-presets-content" hidden={!presetsOpen}>
            {loading ? (
              <p className="login-presets-status" role="status">
                <LoaderCircle size={16} className="animate-spin" /> Đang tải tài khoản…
              </p>
            ) : error ? (
              <div className="login-presets-status" role="alert">
                <span>{errorMessage(error)}</span>
                <button type="button" className="login-text-button" onClick={retry}>
                  Thử lại
                </button>
              </div>
            ) : users.length === 0 ? (
              <p className="login-presets-status">Chưa có tài khoản.</p>
            ) : (
              users.map((account) => (
                <button
                  key={account.id}
                  type="button"
                  className="login-preset-account"
                  disabled={submitting}
                  onClick={() => fillAccount(account)}
                >
                  <span className="login-preset-details">
                    <strong>{account.display_name}</strong>
                    <span>{account.role}</span>
                  </span>
                  <span className="login-preset-select">
                    Chọn <ArrowRight size={14} aria-hidden="true" />
                  </span>
                </button>
              ))
            )}
          </div>
        </div>

        <p className="login-footnote">
          <ShieldCheck size={14} aria-hidden="true" />
          <span>Hệ thống phân tích thông tin dữ liệu doanh nghiệp an toàn</span>
        </p>
      </section>
    </main>
  );
}
