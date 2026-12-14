// Вспомогательный JSON-парсер, чтобы учебный API не требовал сторонних библиотек.
// Для промышленного проекта лучше использовать готовую библиотеку сериализации.
object Json {
    fun parse(text: String): Any? = Parser(text).run {
        val result = value()
        whitespace()
        require(end()) { "Unexpected trailing characters" }
        result
    }

    fun quote(text: String): String = buildString {
        append('"')
        for (c in text) when (c) {
            '"' -> append("\\\"")
            '\\' -> append("\\\\")
            '\b' -> append("\\b")
            '\u000c' -> append("\\f")
            '\n' -> append("\\n")
            '\r' -> append("\\r")
            '\t' -> append("\\t")
            else -> if (c < ' ' || c.isSurrogate()) append("\\u%04x".format(c.code)) else append(c)
        }
        append('"')
    }

    private class Parser(val text: String) {
        private var i = 0
        fun end() = i == text.length
        fun whitespace() { while (i < text.length && text[i] in " \t\r\n") i++ }
        private fun take(c: Char): Boolean {
            whitespace()
            if (i < text.length && text[i] == c) { i++; return true }
            return false
        }
        private fun expect(c: Char) { require(take(c)) { "Expected $c" } }
        fun value(depth: Int = 0): Any? {
            require(depth < 100) { "JSON too deeply nested" }
            whitespace()
            require(!end()) { "Missing value" }
            return when (text[i]) {
                '"' -> string()
                '{' -> {
                    i++
                    val map = linkedMapOf<String, Any?>()
                    if (!take('}')) {
                        do { val key = string(); expect(':'); map[key] = value(depth + 1) } while (take(','))
                        expect('}')
                    }
                    map
                }
                '[' -> {
                    i++
                    val items = mutableListOf<Any?>()
                    if (!take(']')) { do { items.add(value(depth + 1)) } while (take(',')); expect(']') }
                    items
                }
                't' -> { literal("true"); true }
                'f' -> { literal("false"); false }
                'n' -> { literal("null"); null }
                else -> {
                    val m = Regex("-?(0|[1-9][0-9]*)(\\.[0-9]+)?([eE][+-]?[0-9]+)?").find(text, i)
                    require(m != null && m.range.first == i) { "Invalid value" }
                    i += m.value.length
                    m.value.toBigDecimal()
                }
            }
        }
        private fun literal(word: String) { require(text.startsWith(word, i)); i += word.length }
        private fun string(): String {
            expect('"')
            return buildString {
                while (i < text.length) {
                    val c = text[i++]
                    if (c == '"') return@buildString
                    require(c >= ' ')
                    if (c != '\\') append(c) else {
                        require(i < text.length)
                        when (val e = text[i++]) {
                            '"', '\\', '/' -> append(e)
                            'b' -> append('\b')
                            'f' -> append('\u000c')
                            'n' -> append('\n')
                            'r' -> append('\r')
                            't' -> append('\t')
                            'u' -> {
                                require(i + 4 <= text.length)
                                val hex = text.substring(i, i + 4)
                                require(hex.all { it in '0'..'9' || it in 'a'..'f' || it in 'A'..'F' })
                                append(hex.toInt(16).toChar()); i += 4
                            }
                            else -> throw IllegalArgumentException("Invalid escape")
                        }
                    }
                }
                throw IllegalArgumentException("Unclosed string")
            }
        }
    }
}
