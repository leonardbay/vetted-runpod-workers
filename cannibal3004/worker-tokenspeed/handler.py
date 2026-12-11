"""Runpod serverless entrypoint for the TokenSpeed worker."""

import logging

import runpod

from src import config, engine, routes

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)

engine.start()

runpod.serverless.start(
    {
        "handler": routes.handler,
        "concurrency_modifier": lambda _current: config.MAX_CONCURRENCY,
        "return_aggregate_stream": True,
    }
)
