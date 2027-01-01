"""Kafka: the bus for the full profile."""
from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer, TopicPartition

from ...application.ports import Delivery, Message


class KafkaBus:
    def __init__(self, servers: str) -> None:
        self._servers = servers
        self._producer: AIOKafkaProducer | None = None

    async def start(self) -> None:
        # acks=all waits for every in-sync copy before we call an event published.
        self._producer = AIOKafkaProducer(bootstrap_servers=self._servers, acks="all", linger_ms=5)
        await self._producer.start()

    async def close(self) -> None:
        if self._producer:
            await self._producer.stop()

    async def publish(self, topic: str, messages: Sequence[Message]) -> None:
        if self._producer is None:
            raise RuntimeError("call start() first")
        # The key keeps everything about one conversation in order on one partition.
        sent = [
            await self._producer.send(topic, json.dumps(m.body).encode(), key=m.key.encode()) for m in messages
        ]
        for result in sent:
            await result

    @asynccontextmanager
    async def consume(self, topic: str, group: str) -> AsyncIterator[AsyncIterator[Delivery]]:
        consumer = AIOKafkaConsumer(
            topic, bootstrap_servers=self._servers, group_id=group, enable_auto_commit=False,
            auto_offset_reset="earliest", metadata_max_age_ms=10_000,
        )
        await consumer.start()
        try:
            yield self._read(consumer)
        finally:
            await consumer.stop()

    async def _read(self, consumer: AIOKafkaConsumer) -> AsyncIterator[Delivery]:
        async for record in consumer:
            place, offset = TopicPartition(record.topic, record.partition), record.offset + 1

            async def acknowledge(place: TopicPartition = place, offset: int = offset) -> None:
                await consumer.commit({place: offset})

            yield Delivery(
                Message(record.key.decode(), json.loads(record.value)), acknowledge,
                {"partition": record.partition, "offset": record.offset},
            )
