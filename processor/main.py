"""Processor entry point — start the stream consumer."""

from __future__ import annotations

import structlog

from processor.consumer import StreamConsumer


def main() -> None:
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(0),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
    )

    consumer = StreamConsumer()
    consumer.run()


if __name__ == "__main__":
    main()
