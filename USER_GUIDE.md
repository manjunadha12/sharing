# User Guide

## Starting a Teaching Session

### Teacher (`TeacherStudio.exe`)
1. Open **Settings** and confirm the **Backend Server URL** points to your running server (local `http://127.0.0.1:8000` or deployed `https://...`).
2. Go to **Connect to Student** → **Register** (first time) or **Sign In** with your Teacher account.
3. Enter a lesson title and click **Create Teaching Session**.
4. Copy and send the 8-character **Temporary Access Code** to your student.

### Student (`StudentStudio.exe`)
1. Open **Settings** and verify the same **Backend Server URL**.
2. On **Join Session**, enter your name and the teacher's 8-character code.
3. Click **Request to Join Session**.
4. Review the teacher's identity in the permission dialog. Check the permissions you allow (keep remote control unchecked if you only want screen viewing!).
5. Click **Accept & Connect**.

## Drawing Over VS Code (Digital Pen)

1. Open **Remote Screen** in `TeacherStudio.exe`.
2. Click **Open VS Code** (if remote control is granted) or ask the student to open VS Code.
3. Click **Annotate: OFF** to switch it to **Annotate: ON**.
4. Pick Pen, Highlighter, Arrow, Circle, Rectangle, Underline, or Text, choose color & thickness (1–20 px), and draw directly over the code!
5. Click **Annotate: ON** again to return to normal mouse/keyboard control.
6. Export annotations anytime as **PNG** or **PDF**.

## Notes, Whiteboard, Code Editor, Files & Voice

- **Digital Notepad:** Use 🔒 Private pages for your own prep and 🌐 Shared pages to collaborate live. Export as TXT or PDF.
- **Whiteboard:** Pan with middle-mouse or Pan tool; zoom with `Ctrl + Mouse Wheel` or `+/-` buttons.
- **Code Editor:** Supports Python, Java, C, C++, HTML, CSS, JavaScript, and SQL. Click **Broadcast to Student** to send a demo tab live.
- **File Transfer:** Drag & drop files into the panel. Verified with SHA-256 and never auto-executed.
- **Voice & Chat:** Choose your mic/speaker, click **Start Voice**, and unmute.
