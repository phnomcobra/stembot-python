"""Unit tests for message queue filtering behavior."""
import os
import tempfile
import unittest
from unittest.mock import patch

from stembot.dao import Collection
from stembot.enums import ControlFormType, NetworkMessageType
from stembot.messaging import filter_network_messages, pull_filtered_network_messages
from stembot.models.control import SyncProcess
from stembot.models.network import NetworkMessage, NetworkMessagesRequest, NetworkTicket, Ping
from stembot.models.routing import Route


class _CollectionRouter:
    """Patchable stand-in that routes Collection[T](name) calls to prepared collections."""

    collections = {}

    def __class_getitem__(cls, _item):
        def factory(collection_name, _connection_str=None, _in_memory=False, _model=None):
            return cls.collections[collection_name]

        return factory


class TestPullNetworkMessagesWhitelist(unittest.TestCase):
    """Verify whitelist filtering and error-ticket requeueing."""

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.old_cwd = os.getcwd()
        os.chdir(self.tempdir.name)

        self.messages = Collection[NetworkMessage]("messages")
        self.messages.create_attribute("dest", "/dest")
        self.messages.create_attribute("timestamp", "/timestamp")

        self.routes = Collection[Route]("routes")

        _CollectionRouter.collections = {
            "messages": self.messages,
            "routes": self.routes,
        }
        self.collection_patch = patch("stembot.messaging.Collection", _CollectionRouter)
        self.collection_patch.start()

        self.addCleanup(self.collection_patch.stop)
        self.addCleanup(self.tempdir.cleanup)
        self.addCleanup(os.chdir, self.old_cwd)

    def tearDown(self):
        self.messages.destroy()
        self.routes.destroy()

    def _seed_routes(self):
        self.routes.upsert_object(Route(agtuuid="relay", gtwuuid="src", weight=1))

    def test_network_whitelist_filters_disallowed_ticket_and_enqueues_error(self):
        self._seed_routes()

        self.messages.upsert_object(Ping(src="origin", dest="src", isrc="origin"))
        self.messages.upsert_object(
            NetworkTicket(
                src="origin",
                dest="src",
                isrc="origin",
                form=SyncProcess(command="echo hi"),
                type=NetworkMessageType.TICKET_REQUEST,
            )
        )

        request = NetworkMessagesRequest(
            src="origin",
            isrc="src",
            network_whitelist=[NetworkMessageType.PING],
        )

        messages = pull_filtered_network_messages(request)

        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].type, NetworkMessageType.PING)

        pending = self.messages.find()
        self.assertEqual(len(pending), 1)
        response = pending[0].object
        self.assertEqual(response.type, NetworkMessageType.TICKET_RESPONSE)
        self.assertEqual(response.src, "src")
        self.assertEqual(response.dest, "origin")
        self.assertIn("not allowed by whitelist", response.error)

    def test_control_whitelist_filters_disallowed_ticket_and_enqueues_error(self):
        self._seed_routes()

        self.messages.upsert_object(
            NetworkTicket(
                src="origin",
                dest="src",
                isrc="origin",
                form=SyncProcess(command="echo hi"),
                type=NetworkMessageType.TICKET_REQUEST,
            )
        )

        request = NetworkMessagesRequest(
            src="origin",
            isrc="src",
            control_whitelist=[ControlFormType.GET_PEERS],
        )

        messages = pull_filtered_network_messages(request)

        self.assertEqual(messages, [])

        pending = self.messages.find()
        self.assertEqual(len(pending), 1)
        response = pending[0].object
        self.assertEqual(response.type, NetworkMessageType.TICKET_RESPONSE)
        self.assertEqual(response.src, "src")
        self.assertEqual(response.dest, "origin")
        self.assertIn("not allowed by whitelist", response.error)
        self.assertEqual(response.form['type'], ControlFormType.SYNC_PROCESS)


class TestFilterNetworkMessagesMaxSize(unittest.TestCase):
    """Verify max_message_size filtering and error-ticket requeueing in filter_network_messages."""

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.old_cwd = os.getcwd()
        os.chdir(self.tempdir.name)

        self.messages = Collection[NetworkMessage]("messages")
        self.messages.create_attribute("dest", "/dest")
        self.messages.create_attribute("timestamp", "/timestamp")

        _CollectionRouter.collections = {
            "messages": self.messages,
        }
        self.collection_patch = patch("stembot.messaging.Collection", _CollectionRouter)
        self.collection_patch.start()

        self.addCleanup(self.collection_patch.stop)
        self.addCleanup(self.tempdir.cleanup)
        self.addCleanup(os.chdir, self.old_cwd)

    def tearDown(self):
        self.messages.destroy()

    @staticmethod
    def _byte_size(msg) -> int:
        # Mirrors the byte-size computation used by filter_network_messages.
        return len(msg.model_dump_json().encode())

    def test_no_max_message_size_passes_messages_through_unfiltered(self):
        ping = Ping(src="origin", dest="src", isrc="origin")
        request = NetworkMessagesRequest(src="origin", isrc="src")

        result = filter_network_messages(request, [ping])

        self.assertEqual(result, [ping])
        self.assertEqual(self.messages.find(), [])

    def test_message_at_or_under_max_size_is_kept(self):
        ping = Ping(src="origin", dest="src", isrc="origin")
        request = NetworkMessagesRequest(
            src="origin",
            isrc="src",
            max_message_size=self._byte_size(ping),
        )

        result = filter_network_messages(request, [ping])

        self.assertEqual(result, [ping])
        self.assertEqual(self.messages.find(), [])

    def test_oversized_non_ticket_message_is_dropped_without_error_response(self):
        ping = Ping(src="origin", dest="src", isrc="origin")
        request = NetworkMessagesRequest(
            src="origin",
            isrc="src",
            max_message_size=self._byte_size(ping) - 1,
        )

        result = filter_network_messages(request, [ping])

        self.assertEqual(result, [])
        self.assertEqual(self.messages.find(), [])

    def test_oversized_ticket_request_is_dropped_and_enqueues_error_response(self):
        ticket = NetworkTicket(
            src="origin",
            dest="src",
            isrc="origin",
            form=SyncProcess(command="echo hi"),
            type=NetworkMessageType.TICKET_REQUEST,
        )
        request = NetworkMessagesRequest(
            src="origin",
            isrc="src",
            max_message_size=self._byte_size(ticket) - 1,
        )

        result = filter_network_messages(request, [ticket])

        self.assertEqual(result, [])

        pending = self.messages.find()
        self.assertEqual(len(pending), 1)
        response = pending[0].object
        self.assertEqual(response.type, NetworkMessageType.TICKET_RESPONSE)
        self.assertEqual(response.src, "src")
        self.assertEqual(response.dest, "origin")
        self.assertIn("exceeds max size", response.error)

    def test_max_size_filter_applies_after_whitelist_filters(self):
        ping = Ping(src="origin", dest="src", isrc="origin")
        ticket = NetworkTicket(
            src="origin",
            dest="src",
            isrc="origin",
            form=SyncProcess(command="echo hi"),
            type=NetworkMessageType.TICKET_REQUEST,
        )
        request = NetworkMessagesRequest(
            src="origin",
            isrc="src",
            network_whitelist=[NetworkMessageType.PING],
            max_message_size=self._byte_size(ping) - 1,
        )

        result = filter_network_messages(request, [ping, ticket])

        # The ticket is dropped by the network whitelist first (no size-based error
        # response), then the surviving ping is dropped for exceeding max size.
        self.assertEqual(result, [])

        pending = self.messages.find()
        self.assertEqual(len(pending), 1)
        response = pending[0].object
        self.assertIn("not allowed by whitelist", response.error)
