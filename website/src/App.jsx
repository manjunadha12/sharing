import React, { useEffect, useState } from 'react';

const COLOR_THEMES = [
  { id: 'white', label: 'White & Grey', swatch: '#d1d5db' },
  { id: 'blue', label: 'Ocean Blue', swatch: '#2563eb' },
  { id: 'green', label: 'Emerald Green', swatch: '#059669' },
  { id: 'purple', label: 'Royal Purple', swatch: '#7c3aed' },
  { id: 'amber', label: 'Warm Amber', swatch: '#d97706' },
  { id: 'dark', label: 'Midnight Dark', swatch: '#1e293b' },
];

const FEATURES = [
  { icon: '🔑', title: 'Google Sign-In & Modern Auth', desc: 'Redesigned split-screen launch login with Google OAuth 2.0, Email/Password accounts, quick student session codes, and an Offline Workspace mode.' },
  { icon: '✅', title: 'Built-in To-Do Checklists', desc: 'Plan every lesson with priority badges (High/Medium/Low), categories, due dates, progress bar, folder linking, and cloud + offline persistence.' },
  { icon: '📁', title: 'Custom Folders Vault', desc: 'Save and organize code snippets, lesson notes, links, homework prompts, and imported files inside color-coded custom folders.' },
  { icon: '✏️', title: 'Digital Pen Over VS Code', desc: 'Draw freehand explanations, highlight code lines, drop arrows, circles, rects, underlines, and text notes right over shared VS Code.' },
  { icon: '🖥️', title: 'Permission-Based Remote Control', desc: 'Separate explicit consent for screen viewing vs mouse/keyboard control, plus an always-visible safety banner and instant Pause / Disconnect.' },
  { icon: '💻', title: 'Notepad, Whiteboard & 8-Lang IDE', desc: 'Rich-text Private/Shared Notepad, zoomable Whiteboard, multi-tab Code Editor (Python, Java, C, C++, HTML, CSS, JS, SQL), Files & Voice.' },
];

const STEPS = [
  ['Download Teacher & Student EXEs', 'Grab TeacherStudio.exe and StudentStudio.exe from the Download page and verify their SHA-256 checksums.'],
  ['Sign In with Google or Email', 'Launch the new split-screen login — choose Continue with Google, Email/Password, Student Quick Code, or Offline Mode.'],
  ['Organize Prep with To-Do & Folders', 'Use the To-Do List to track upcoming lesson topics and save starter code, links, and notes in color-coded Folders.'],
  ['Create a Temporary Session Code', 'Click Create Teaching Session on Teacher Studio to get a secure expiring 8-character code.'],
  ['Student Explicitly Approves', 'She enters the code in Student Studio and separately grants Screen View and Remote Mouse/Keyboard Control.'],
  ['Teach Live Over VS Code', 'Toggle Annotate: ON to draw, highlight, and explain live while sharing notes, whiteboard, code demos, files & voice!'],
];

const FAQS = [
  ['How does Google Sign-In work?', 'The FastAPI backend supports real Google OAuth 2.0 Authorization Code flow. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to backend/.env and the "Continue with Google" button opens your browser and securely returns you into the desktop app.'],
  ['Do To-Do lists and Folders work offline?', 'Yes! Every change saves locally to JSON immediately AND syncs automatically with PostgreSQL/SQLite when you are signed in to your server.'],
  ['Can a teacher connect without permission?', 'Never. Screen viewing and remote control are separate explicit permissions enforced both on the Student UI and on the FastAPI server.'],
  ['What about Windows SmartScreen warnings?', 'Unsigned builds trigger "Windows protected your PC." Verify the SHA-256 checksum with PowerShell Get-FileHash before clicking More info → Run anyway.'],
];

function DownloadCard({ role, title, subtitle, info, accentClass }) {
  const [copied, setCopied] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const sha = info?.sha256 || 'PENDING_BUILD';
  const hasRealUrl = info?.url && !info.url.includes('YOUR_GITHUB_USER');
  const sizeLabel = info?.size_mb > 0 ? `${info.size_mb} MB` : 'Built locally';
  const filename = info?.filename || `${role}.exe`;

  const copySha = () => {
    if (!navigator.clipboard) return;
    navigator.clipboard.writeText(sha);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="card">
      <div className="icon-box">{role === 'teacher' ? '⚡' : '🎓'}</div>
      <h3>{title}</h3>
      <p>{subtitle}</p>
      <table className="meta-table">
        <tbody>
          <tr><td>Filename</td><td><code>{info?.filename || `${role}.exe`}</code></td></tr>
          <tr><td>Version</td><td>v{info?.version || '1.0.0'}</td></tr>
          <tr><td>File Size</td><td>{sizeLabel}</td></tr>
          <tr><td>Release Date</td><td>{info?.release_date || '2026-12-23'}</td></tr>
          <tr><td>Compatibility</td><td>Windows 10 / 11 (64-bit)</td></tr>
        </tbody>
      </table>
      <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 8 }}>SHA-256 Checksum:</div>
      <div className="sha-box">{sha}</div>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 14 }}>
        <a
          className={`btn ${accentClass}`}
          href={hasRealUrl ? info.url : '#'}
          download={hasRealUrl ? filename : undefined}
          onClick={(e) => {
            if (!hasRealUrl) {
              e.preventDefault();
              alert('Release file URL is not configured yet in website/public/releases.json.');
              return;
            }
            setDownloading(true);
            setTimeout(() => setDownloading(false), 3000);
          }}
        >
          {downloading ? `✓ Downloading ${filename}…` : `⬇ Download ${filename}`}
        </a>
        <button className="btn" onClick={copySha}>{copied ? '✓ Copied!' : 'Copy SHA-256'}</button>
      </div>
    </div>
  );
}

export default function App() {
  const [page, setPage] = useState('home');
  const [previewTab, setPreviewTab] = useState('screen');
  const [theme, setTheme] = useState(() => localStorage.getItem('studio-theme') || 'white');
  const [release, setRelease] = useState(null);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem('studio-theme', theme);
  }, [theme]);

  useEffect(() => {
    fetch('/releases.json')
      .then((r) => r.json())
      .then(setRelease)
      .catch(() => setRelease(null));
  }, []);

  const teacherInfo = release ? { ...release.downloads?.teacher, version: release.version, release_date: release.release_date } : null;
  const studentInfo = release ? { ...release.downloads?.student, version: release.version, release_date: release.release_date } : null;

  return (
    <>
      <header className="navbar">
        <div className="container nav-inner">
          <div className="brand" onClick={() => setPage('home')}>
            <img src="/logo.png" alt="Remote Coding Teaching Studio" />
            <span>Remote Coding Teaching Studio</span>
          </div>
          <nav className="nav-links">
            {[
              ['home', 'Home'],
              ['download', 'Download'],
              ['howto', 'How to Use'],
              ['security', 'Security'],
              ['support', 'Support'],
            ].map(([id, label]) => (
              <button key={id} className={`nav-btn ${page === id ? 'active' : ''}`} onClick={() => setPage(id)}>
                {label}
              </button>
            ))}
            <div className="theme-swatches" title="Choose colour theme">
              {COLOR_THEMES.map((t) => (
                <button
                  key={t.id}
                  className={`swatch-btn ${theme === t.id ? 'active' : ''}`}
                  style={{ backgroundColor: t.swatch }}
                  title={t.label}
                  aria-label={`Switch to ${t.label} theme`}
                  onClick={() => setTheme(t.id)}
                />
              ))}
            </div>
          </nav>
        </div>
      </header>

      <main className="container">
        {page === 'home' && (
          <>
            <section className="hero">
              <div className="pill-row">
                <span className="pill">🔑 Google Sign-In &amp; Offline Workspace</span>
                <span className="pill cyan">✅ To-Do Checklists • 📁 Folders Vault</span>
              </div>
              <h1>Your All-in-One Studio for Live Coding Lessons.</h1>
              <p>
                Remotely view and control your student’s laptop with explicit permission, draw over VS Code with a digital pen,
                organize lesson prep inside custom Folders &amp; To-Do lists, and share notes, whiteboard, code, files, and voice in real time.
              </p>
              <div className="hero-actions">
                <a className="btn btn-primary" href={teacherInfo?.url || 'https://github.com/manjunadha12/sharing/releases/download/v1.0.0/TeacherStudio.exe'} download="TeacherStudio.exe">⬇ Download TeacherStudio.exe</a>
                <a className="btn btn-green" href={studentInfo?.url || 'https://github.com/manjunadha12/sharing/releases/download/v1.0.0/StudentStudio.exe'} download="StudentStudio.exe">⬇ Download StudentStudio.exe</a>
                <button className="btn" onClick={() => setPage('download')}>Checksums &amp; Details →</button>
              </div>

              <div className="showcase">
                <div className="showcase-tabs">
                  {[
                    ['screen', '✏️ Remote Screen & Pen'],
                    ['todo', '✅ To-Do Checklist'],
                    ['folders', '📁 Folders Vault'],
                    ['auth', '🔑 Google Sign-In'],
                  ].map(([id, label]) => (
                    <button key={id} className={`tab-chip ${previewTab === id ? 'active' : ''}`} onClick={() => setPreviewTab(id)}>
                      {label}
                    </button>
                  ))}
                </div>

                <div className="showcase-body">
                  {previewTab === 'screen' && (
                    <div className="mock-grid">
                      <div className="mock-box">
                        <pre style={{ margin: 0, fontSize: 13.5, lineHeight: 1.9 }}>{`def binary_search(arr, target):
    lo, hi = 0, len(arr) - 1
    while lo <= hi:
        `}<span className="ann-highlight">{`mid = (lo + hi) // 2`}</span>{`
        if arr[mid] == target:
            return mid`}</pre>
                        <div style={{ marginTop: 14, display: 'inline-block', padding: '7px 12px', border: '2px solid var(--accent)', background: 'var(--accent-soft)', borderRadius: 8, color: 'var(--text)', fontWeight: 700, fontSize: 13 }}>
                          ← Live pen note: never touches source file!
                        </div>
                      </div>
                      <div className="mock-box">
                        <strong style={{ display: 'block', marginBottom: 8 }}>Shared Teaching Note</strong>
                        <p style={{ color: 'var(--muted)', fontSize: 13.5, margin: 0 }}>
                          • Time Complexity: <strong style={{ color: 'var(--text)' }}>O(log n)</strong><br />
                          • Space Complexity: <strong style={{ color: 'var(--text)' }}>O(1)</strong><br /><br />
                          Auto-saved &amp; synced live with conflict-safe merge.
                        </p>
                      </div>
                    </div>
                  )}

                  {previewTab === 'todo' && (
                    <div>
                      <div className="todo-item"><span>☑ Prepare recursion examples for Maya</span><span className="badge-high">HIGH</span></div>
                      <div className="todo-item"><span>☐ Review homework PR (binary search)</span><span className="badge-med">MEDIUM</span></div>
                      <div className="todo-item"><span>☐ Save SQL join cheat sheet to Folders</span><span className="badge-low">LOW</span></div>
                      <p style={{ color: 'var(--muted)', fontSize: 13, marginTop: 12 }}>Filter by All / Active / Completed / High Priority • Link tasks directly to custom Folders.</p>
                    </div>
                  )}

                  {previewTab === 'folders' && (
                    <div className="grid-3">
                      <div className="folder-tile"><strong style={{ color: 'var(--text)' }}>📁 Python Basics</strong><span style={{ color: 'var(--muted)', fontSize: 13 }}>Loops, functions, starter demos</span></div>
                      <div className="folder-tile"><strong style={{ color: 'var(--text)' }}>📁 DSA &amp; Algorithms</strong><span style={{ color: 'var(--muted)', fontSize: 13 }}>Trees, graphs, complexity notes</span></div>
                      <div className="folder-tile"><strong style={{ color: 'var(--text)' }}>📁 Student Homework</strong><span style={{ color: 'var(--muted)', fontSize: 13 }}>Assignments, feedback &amp; links</span></div>
                    </div>
                  )}

                  {previewTab === 'auth' && (
                    <div className="mock-grid">
                      <div className="mock-box">
                        <h3 style={{ marginTop: 0 }}>Modern Split-Screen Login</h3>
                        <p style={{ color: 'var(--muted)', fontSize: 14 }}>Both desktop apps open to a sleek new auth screen with:</p>
                        <ul style={{ color: 'var(--text)', fontSize: 14, paddingLeft: 18 }}>
                          <li><strong>Continue with Google</strong> (OAuth 2.0 browser flow)</li>
                          <li><strong>Email &amp; Password</strong> sign-in / registration</li>
                          <li><strong>Student Quick Code</strong> instant join</li>
                          <li><strong>Offline Mode</strong> for local Notes, To-Do &amp; Folders</li>
                        </ul>
                      </div>
                      <div className="mock-box" style={{ display: 'grid', placeItems: 'center' }}>
                        <div style={{ background: '#ffffff', color: '#111827', border: '1px solid #d1d5db', padding: '12px 24px', borderRadius: 10, fontWeight: 700, boxShadow: '0 4px 12px rgba(0,0,0,0.08)' }}>
                          G &nbsp; Continue with Google
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </section>

            <section className="section">
              <h2>Rebuilt for Power &amp; Clarity</h2>
              <p className="section-sub">Every feature works together seamlessly — from Google sign-in to organized lesson vaults.</p>
              <div className="grid-3">
                {FEATURES.map((f) => (
                  <div key={f.title} className="card">
                    <div className="icon-box">{f.icon}</div>
                    <h3>{f.title}</h3>
                    <p>{f.desc}</p>
                  </div>
                ))}
              </div>
            </section>

            <section className="section">
              <h2>Frequently Asked Questions</h2>
              <div className="grid-2">
                {FAQS.map(([q, a]) => (
                  <div key={q} className="card"><h3>{q}</h3><p>{a}</p></div>
                ))}
              </div>
            </section>
          </>
        )}

        {page === 'download' && (
          <section className="section">
            <h2>Download Windows Applications</h2>
            <p className="section-sub">Standalone 64-bit Windows executables — no Python installation needed. Checksums updated automatically by <code>build_exe.py</code>.</p>
            <div className="grid-2">
              <DownloadCard role="teacher" title="Teacher Studio" subtitle="12-section workspace: Google Sign-In, Remote Screen & Pen, To-Do List, Folders Vault, Notepad, Whiteboard, 8-Lang Code Editor, Files, Voice & History." info={teacherInfo} accentClass="btn-primary" />
              <DownloadCard role="student" title="Student Studio" subtitle="Consent-first companion: Google / Quick Code login, separate Screen & Control permissions, always-visible safety banner, To-Do List, Folders & live collaboration." info={studentInfo} accentClass="btn-green" />
            </div>
            <div className="notice">
              <strong>Unsigned Build / SmartScreen Notice:</strong>{' '}
              {release?.signing_notice || 'Verify the SHA-256 checksum with PowerShell before clicking More info → Run anyway.'}
              <pre style={{ margin: '8px 0 0', color: 'var(--text)', fontSize: 12.5 }}>Get-FileHash .\TeacherStudio.exe -Algorithm SHA256</pre>
            </div>
          </section>
        )}

        {page === 'howto' && (
          <section className="section">
            <h2>How to Use Remote Coding Teaching Studio</h2>
            <p className="section-sub">From launch to live annotated lesson in minutes.</p>
            {STEPS.map(([title, desc], i) => (
              <div key={title} className="step-card">
                <div className="step-num">{i + 1}</div>
                <div><h3 style={{ margin: '0 0 4px' }}>{title}</h3><p style={{ margin: 0, color: 'var(--muted)' }}>{desc}</p></div>
              </div>
            ))}
          </section>
        )}

        {page === 'security' && (
          <section className="section">
            <h2>Privacy &amp; Security</h2>
            <div className="grid-2">
              <div className="card"><h3>Google OAuth 2.0 + Rotating JWT</h3><p>Verified Google identity tokens, bcrypt password hashing, short-lived JWT access tokens, and server-side JTI revocation.</p></div>
              <div className="card"><h3>Explicit Dual-Layer Consent</h3><p>Screen viewing and remote control are separate permissions. Remote input is blocked on the backend unless explicitly approved and unpaused.</p></div>
              <div className="card"><h3>Always-Visible Student Banner</h3><p>A persistent top banner and floating status indicator let the student pause control, stop screen sharing, or disconnect instantly.</p></div>
              <div className="card"><h3>SHA-256 Files &amp; Safe Code Run</h3><p>Executable extensions are blocked, file checksums are verified, and running code in the IDE always asks confirmation with a 10-second timeout.</p></div>
            </div>
          </section>
        )}

        {page === 'support' && (
          <section className="section">
            <h2>Support &amp; Troubleshooting</h2>
            <div className="grid-2">
              <div className="card"><h3>Enabling Live Google Sign-In</h3><p>Create a Web OAuth Client in Google Cloud Console, add redirect URI <code>/api/auth/google/callback</code>, and set <code>GOOGLE_CLIENT_ID</code> &amp; <code>GOOGLE_CLIENT_SECRET</code> in <code>backend/.env</code>.</p></div>
              <div className="card"><h3>Using Offline Mode</h3><p>Click <strong>Continue Offline</strong> on the login screen to use Digital Notepad, To-Do List, Folders Vault, Whiteboard, and Code Editor without a running server.</p></div>
              <div className="card"><h3>Connecting Over Different Wi-Fi</h3><p>Deploy the FastAPI backend with TURN configured (Coturn or managed provider) and enter the <code>https://</code> URL in Settings.</p></div>
              <div className="card"><h3>Local Logs &amp; Verification</h3><p>Desktop logs live in <code>%APPDATA%\RemoteCodingStudio\logs\</code>. Always verify downloaded EXEs using <code>Get-FileHash</code>.</p></div>
            </div>
          </section>
        )}
      </main>

      <footer className="footer">
        <div className="container" style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 12 }}>
          <span>© 2026 Remote Coding Teaching Studio</span>
          <span>Google Sign-In • To-Do Lists • Folders Vault • Consent-First Security</span>
        </div>
      </footer>
    </>
  );
}
