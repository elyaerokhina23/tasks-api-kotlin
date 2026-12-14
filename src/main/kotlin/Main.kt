import com.sun.net.httpserver.HttpExchange
import com.sun.net.httpserver.HttpServer
import java.net.InetSocketAddress

// Модель задачи. База данных для учебного примера не нужна.
data class Task(val id: Int, val title: String) {
    fun json() = """{"id":$id,"title":${Json.quote(title)}}"""
}

fun main() {
    val tasks = mutableListOf(Task(1, "Learn API testing"))
    var nextId = 2
    val port = System.getenv("API_PORT")?.toIntOrNull() ?: 3000
    val server = HttpServer.create(InetSocketAddress("127.0.0.1", port), 0)

    server.createContext("/") { exchange ->
        val path = exchange.requestURI.path
        val method = exchange.requestMethod
        val match = Regex("/tasks/(\\d+)").matchEntire(path)

        // Обработчик по умолчанию выполняет запросы последовательно.
        when {
            method == "GET" && path == "/tasks" -> {
                exchange.sendJson(200, tasks.joinToString(",", "[", "]") { it.json() })
            }
            method == "POST" && path == "/tasks" -> {
                val body = try {
                    Json.parse(exchange.requestBody.bufferedReader(Charsets.UTF_8).use { it.readText() })
                } catch (_: IllegalArgumentException) {
                    exchange.sendError(400, "Invalid JSON")
                    return@createContext
                }
                val title = (body as? Map<*, *>)?.get("title") as? String
                if (title.isNullOrBlank()) {
                    exchange.sendError(400, "Title is required")
                } else {
                    val task = Task(nextId++, title)
                    tasks.add(task)
                    exchange.sendJson(201, task.json())
                }
            }
            method == "GET" && match != null -> {
                val id = match.groupValues[1].toIntOrNull()
                val task = tasks.find { it.id == id }
                if (task == null) exchange.sendError(404, "Task not found")
                else exchange.sendJson(200, task.json())
            }
            method == "DELETE" && match != null -> {
                val id = match.groupValues[1].toIntOrNull()
                if (id == null || !tasks.removeIf { it.id == id }) {
                    exchange.sendError(404, "Task not found")
                } else {
                    exchange.sendResponseHeaders(204, -1)
                    exchange.close()
                }
            }
            else -> exchange.sendError(404, "Not found")
        }
    }
    server.start()
    println("API: http://127.0.0.1:$port/tasks")
}

private fun HttpExchange.sendJson(status: Int, json: String) {
    val bytes = json.toByteArray(Charsets.UTF_8)
    responseHeaders.set("Content-Type", "application/json; charset=utf-8")
    sendResponseHeaders(status, bytes.size.toLong())
    responseBody.use { it.write(bytes) }
    close()
}

private fun HttpExchange.sendError(status: Int, message: String) =
    sendJson(status, """{"error":${Json.quote(message)}}""")
