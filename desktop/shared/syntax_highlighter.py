"""VS Code-inspired syntax highlighter for Python, Java, C, C++, HTML, CSS, JavaScript, SQL."""

from __future__ import annotations

import re

from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

_KEYWORDS = {
    "Python": r"\b(and|as|assert|async|await|break|class|continue|def|del|elif|else|except|False|finally|for|from|global|if|import|in|is|lambda|None|nonlocal|not|or|pass|raise|return|True|try|while|with|yield)\b",
    "Java": r"\b(abstract|boolean|break|byte|case|catch|char|class|continue|default|do|double|else|enum|extends|false|final|finally|float|for|if|implements|import|instanceof|int|interface|long|new|null|package|private|protected|public|return|short|static|super|switch|this|throw|throws|true|try|void|while)\b",
    "C": r"\b(auto|break|case|char|const|continue|default|do|double|else|enum|extern|float|for|goto|if|inline|int|long|register|return|short|signed|sizeof|static|struct|switch|typedef|union|unsigned|void|volatile|while|include|define)\b",
    "C++": r"\b(auto|bool|break|case|catch|char|class|const|constexpr|continue|default|delete|do|double|else|enum|explicit|false|float|for|friend|if|include|inline|int|long|namespace|new|nullptr|operator|private|protected|public|return|short|signed|sizeof|static|std|struct|switch|template|this|throw|true|try|typedef|typename|unsigned|using|virtual|void|while)\b",
    "JavaScript": r"\b(async|await|break|case|catch|class|const|continue|default|delete|do|else|export|extends|false|finally|for|from|function|if|import|in|instanceof|let|new|null|of|return|static|super|switch|this|throw|true|try|typeof|undefined|var|void|while|yield)\b",
    "SQL": r"\b(SELECT|FROM|WHERE|INSERT|INTO|VALUES|UPDATE|SET|DELETE|CREATE|TABLE|DROP|ALTER|JOIN|LEFT|RIGHT|INNER|ON|GROUP|BY|ORDER|ASC|DESC|LIMIT|PRIMARY|KEY|INTEGER|TEXT|REAL|BLOB|NOT|NULL|AND|OR|AS|DISTINCT|COUNT|SUM|AVG|MAX|MIN)\b",
    "CSS": r"\b(display|position|color|background|background-color|font-family|font-size|font-weight|margin|padding|border|border-radius|width|height|flex|grid|align-items|justify-content|gap|box-shadow|cursor|transition)\b",
    "HTML": r"</?[a-zA-Z0-9-]+|/?>",
}


def _fmt(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    if bold:
        f.setFontWeight(QFont.Weight.Bold)
    if italic:
        f.setFontItalic(True)
    return f


class CodeSyntaxHighlighter(QSyntaxHighlighter):
    def __init__(self, document, language: str = "Python") -> None:
        super().__init__(document)
        self.language = language
        self.rules: list[tuple[re.Pattern, QTextCharFormat]] = []
        self._build_rules()

    def set_language(self, language: str) -> None:
        self.language = language
        self._build_rules()
        self.rehighlight()

    def _build_rules(self) -> None:
        self.rules.clear()
        kw_fmt = _fmt("#5143D9", bold=True)
        fn_fmt = _fmt("#303749", bold=True)
        str_fmt = _fmt("#B45309")
        num_fmt = _fmt("#0F766E")
        cmt_fmt = _fmt("#788597", italic=True)
        dec_fmt = _fmt("#5545E8", bold=True)

        kw_pat = _KEYWORDS.get(self.language, _KEYWORDS["Python"])
        flags = re.IGNORECASE if self.language == "SQL" else 0
        self.rules.append((re.compile(kw_pat, flags), kw_fmt))
        self.rules.append((re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*(?=\s*\()"), fn_fmt))
        self.rules.append((re.compile(r"\b\d+(\.\d+)?\b"), num_fmt))
        self.rules.append((re.compile(r"@[A-Za-z_][A-Za-z0-9_.]*"), dec_fmt))
        self.rules.append((re.compile(r'"[^"\\]*(\\.[^"\\]*)*"'), str_fmt))
        self.rules.append((re.compile(r"'[^'\\]*(\\.[^'\\]*)*'"), str_fmt))

        if self.language == "Python":
            self.rules.append((re.compile(r"#.*$"), cmt_fmt))
        elif self.language == "SQL":
            self.rules.append((re.compile(r"--.*$"), cmt_fmt))
        elif self.language == "HTML":
            self.rules.append((re.compile(r"<!--.*?-->"), cmt_fmt))
        else:
            self.rules.append((re.compile(r"//.*$"), cmt_fmt))
            self.rules.append((re.compile(r"/\*.*?\*/"), cmt_fmt))

    def highlightBlock(self, text: str) -> None:
        for pattern, fmt in self.rules:
            for m in pattern.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), fmt)
