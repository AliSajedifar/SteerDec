"""Narrow raw-token adapter for javalang 0.13.0; no source projection.

Text blocks remain String tokens with original delimiters, text and positions.
Only LF and CRLF line endings are supported. Unicode escapes retain the
existing extraction limitation. This is not a modern-Java parser or SQL parser.
"""
import re

VERSION = 'javalang-0.13.0-raw-text-blocks-v1'


def tokenize(source):
    from javalang.tokenizer import JavaTokenizer, LexerError

    if re.search(r'\\u+[0-9a-fA-F]{4}', source):
        raise LexerError('unicode_escape_offsets_unsupported')

    class Tokenizer(JavaTokenizer):
        def read_string(self):
            if not self.data.startswith('"""', self.i):
                return super().read_string()
            # Native dispatch reaches here only outside strings and comments.
            pos = self.i + 3
            while pos < self.length and self.data[pos] in ' \t\f':
                pos += 1
            if self.data.startswith('\r\n', pos):
                pos += 2
            elif self.data.startswith('\n', pos):
                pos += 1
            else:
                raise LexerError('text_block_opening_line_terminator_required')
            while pos < self.length:
                if self.data.startswith('"""', pos):
                    self.j = pos + 3
                    return
                char = self.data[pos]
                if char == '\r':
                    if not self.data.startswith('\r\n', pos):
                        raise LexerError('text_block_bare_CR_unsupported')
                    pos += 2
                elif char == '\\':
                    pos += 1
                    if pos >= self.length:
                        break
                    char = self.data[pos]
                    if char in 'bstnfr"\'\\\n':
                        pos += 1
                    elif self.data.startswith('\r\n', pos):
                        pos += 2
                    elif char in '01234567':
                        end = pos + (3 if char in '0123' else 2)
                        pos += 1
                        while pos < min(end, self.length) and self.data[pos] in '01234567':
                            pos += 1
                    else:
                        raise LexerError('text_block_invalid_escape')
                else:
                    pos += 1
            raise LexerError('text_block_unterminated')

        def tokenize(self):
            for token in super().tokenize():
                if token.value.startswith('"""'):
                    # The native lexer has already attached the opening position.
                    # Advance its line state before it reads the following token.
                    self.current_line += token.value.count('\n')
                    self.start_of_line = self.i + token.value.rfind('\n')
                yield token

    yield from Tokenizer(source).tokenize()
