import os

# Los tests no tienen collector: sin esto el ConsoleSpanExporter escribe en un
# stdout ya cerrado al terminar pytest y ensucia la salida con trazas de error.
os.environ.setdefault("OTEL_TRACES_EXPORTER", "none")
