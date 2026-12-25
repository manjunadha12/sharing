"""Application-wide constants, enums, and defaults."""

from __future__ import annotations

APP_NAME = "Remote Coding Teaching Studio"
TEACHER_APP_NAME = "Teacher Studio"
STUDENT_APP_NAME = "Student Studio"
APP_VERSION = "1.0.0"

DEFAULT_SERVER_URL = "https://remote-coding-teaching-studio-api-production.up.railway.app"
DEFAULT_WS_URL = "wss://remote-coding-teaching-studio-api-production.up.railway.app"
DEFAULT_UPDATE_MANIFEST_URL = "https://remote-coding-studio.web.app/releases.json"
DEFAULT_RELEASES_PAGE_URL = "https://remote-coding-studio.web.app"

ANNOTATION_COLORS = [
    ("#EF4444", "Red"),
    ("#FACC15", "Yellow"),
    ("#3B82F6", "Blue"),
    ("#22C55E", "Green"),
    ("#FFFFFF", "White"),
    ("#A855F7", "Purple"),
    ("#F97316", "Orange"),
]

SUPPORTED_LANGUAGES = [
    "Python",
    "Java",
    "C",
    "C++",
    "HTML",
    "CSS",
    "JavaScript",
    "SQL",
]

LANGUAGE_EXTENSIONS = {
    "Python": ".py",
    "Java": ".java",
    "C": ".c",
    "C++": ".cpp",
    "HTML": ".html",
    "CSS": ".css",
    "JavaScript": ".js",
    "SQL": ".sql",
}

EXTENSION_TO_LANGUAGE = {v: k for k, v in LANGUAGE_EXTENSIONS.items()}

FILE_BLOCKED_EXTENSIONS = {
    ".exe", ".msi", ".bat", ".cmd", ".com", ".scr", ".pif", ".vbs", ".vbe",
    ".wsf", ".wsh", ".ps1", ".reg", ".hta", ".cpl", ".dll", ".sys",
}

DEFAULT_CODE_TEMPLATES = {
    "Python": '# Welcome to Remote Coding Teaching Studio\ndef greet(name: str) -> str:\n    return f"Hello, {name}! Ready to code."\n\nif __name__ == "__main__":\n    print(greet("Student"))\n',
    "Java": 'public class Main {\n    public static void main(String[] args) {\n        System.out.println("Hello from Java!");\n    }\n}\n',
    "C": '#include <stdio.h>\n\nint main(void) {\n    printf("Hello from C!\\n");\n    return 0;\n}\n',
    "C++": '#include <iostream>\n\nint main() {\n    std::cout << "Hello from C++!" << std::endl;\n    return 0;\n}\n',
    "HTML": '<!DOCTYPE html>\n<html lang="en">\n<head>\n  <meta charset="UTF-8" />\n  <title>Demo Page</title>\n</head>\n<body>\n  <h1>Hello, Student!</h1>\n</body>\n</html>\n',
    "CSS": 'body {\n  font-family: "Segoe UI", sans-serif;\n  background: #0f172a;\n  color: #f8fafc;\n  padding: 2rem;\n}\n',
    "JavaScript": 'function greet(name) {\n  return `Hello, ${name}!`;\n}\n\nconsole.log(greet("Student"));\n',
    "SQL": 'CREATE TABLE students (\n  id INTEGER PRIMARY KEY,\n  name TEXT NOT NULL,\n  topic TEXT\n);\n\nINSERT INTO students (name, topic) VALUES (\'Maya\', \'Python Loops\');\nSELECT * FROM students;\n',
}
