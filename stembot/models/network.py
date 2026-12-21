"""This module implements the schema for networkmessages."""
from time import time
from typing import List, Literal, Union

from pydantic import BaseModel, Field, ConfigDict, PositiveInt

from stembot.dao.utils import get_uuid_str
from stembot.enums import ControlFormType, NetworkMessageType
from stembot.models.config import CONFIG
from stembot.models.control import Benchmark, CreatePeer, CreateUserKey, DiscoverPeer, GetConfig, GetPeers, Hop
from stembot.models.control import GetRoutes, LoadFile, SyncProcess, WriteFile, GetKeyMetadata
from stembot.models.crypto import KeyDistribution
from stembot.models.routing import Route


class NetworkMessage(BaseModel):
    """Base class for all network messages passed between agents.

    This is the foundational message type for all inter-agent communication.
    All network messages share these core properties for routing and tracking.

    Attributes:
        type: The type of network message (PING, ADVERTISEMENT, TICKET_REQUEST, etc.).
        dest: UUID of the destination agent (None means broadcast).
        src: UUID of the source agent that originated the message.
        isrc: UUID of the immediate sender (for tracking through hops).
        timestamp: Unix timestamp when the message was created.
        objuuid: Optional object UUID for data object association.
        coluuid: Optional collection UUID for data collection association.
    """
    model_config = ConfigDict(extra='allow')

    type:      NetworkMessageType = Field()
    dest:      str | None         = Field(default=None)
    src:       str                = Field(default=CONFIG.agtuuid)
    isrc:      str | None         = Field(default=None)
    timestamp: float | None       = Field(default_factory=time)
    objuuid:   str | None         = Field(default=None)
    coluuid:   str | None         = Field(default=None)


class Ping(NetworkMessage):
    """A simple network ping message to test connectivity.

    Used to verify that a peer agent is reachable and responsive.
    The response is typically an Acknowledgement message.

    Attributes:
        type: Always set to NetworkMessageType.PING.
    """
    type: NetworkMessageType = Field(default=NetworkMessageType.PING)


class ExchangeKeys(NetworkMessage):
    """Perform a cryptographic key exchange with a directly-connected peer.

    An agent assembles this message using its own key distributions, relying on the
    inherited src/dest fields to identify sender and recipient. The remote agent loads
    the received key distributions under the sender's src UUID, then responds with the
    same message type populated with its own key distributions and src.
    When the originating agent receives the response, it updates its key records with
    the received distributions keyed off the responder's src.

    Note:
        Only ever sent directly between adjacent peers (never wrapped in a ticket),
        to prevent key exchanges between non-adjacent agents and to avoid trapping
        key distributions in the messages collection.

    Attributes:
        distributions: The cryptographic key data to be exchanged.
        type: Always set to NetworkMessageType.EXCHANGE_KEYS.
    """
    distributions: List[KeyDistribution] = Field()
    type:          NetworkMessageType    = Field(default=NetworkMessageType.EXCHANGE_KEYS)


class NetworkMessagesRequest(NetworkMessage):
    """Request to retrieve pending messages from an agent.

    Polls a peer agent for any messages that are waiting to be delivered.
    The response contains a NetworkMessagesResponse with a list of messages.

    Attributes:
        limit: Optional limit on the number of messages to retrieve.
        max_message_size: Optional maximum size of the messages (bytes per message) to retrieve.
        network_whitelist: Optional list of NetworkMessageType values to filter messages.
        control_whitelist: Optional list of ControlFormType values to filter messages.
        type: Always set to NetworkMessageType.MESSAGES_REQUEST.
    """
    limit:             PositiveInt | None              = Field(default=None)
    max_message_size:  PositiveInt | None              = Field(default=None)
    network_whitelist: List[NetworkMessageType] | None = Field(default=None)
    control_whitelist: List[ControlFormType] | None    = Field(default=None)
    type:              NetworkMessageType              = Field(default=NetworkMessageType.MESSAGES_REQUEST)


class Acknowledgement(NetworkMessage):
    """Acknowledgement of a received message.

    Confirms receipt of a message and optionally reports status or errors.
    Used for both successful processing and error reporting.

    Attributes:
        ack_type: The type of the original message being acknowledged.
        forwarded: UUID of agent that forwarded this acknowledgement (if any).
        error: Optional error message if processing failed.
        type: Always set to NetworkMessageType.ACKNOWLEDGEMENT.
    """
    ack_type:  NetworkMessageType = Field()
    forwarded: str | None         = Field(default=None)
    error:     str | None         = Field(default=None)
    type:      NetworkMessageType = Field(default=NetworkMessageType.ACKNOWLEDGEMENT)


class Advertisement(NetworkMessage):
    """Advertisement of routes known by an agent.

    Broadcasts routing information to peers to help establish network paths.
    Contains a list of routes the agent knows about.

    Attributes:
        routes: List of Route objects the agent is advertising.
        agtuuid: UUID of the advertising agent.
        type: Always set to NetworkMessageType.ADVERTISEMENT.
    """
    routes:  List[Route]        = Field(default=[])
    agtuuid: str                = Field()
    type:    NetworkMessageType = Field(default=NetworkMessageType.ADVERTISEMENT)


class NetworkMessagesResponse(NetworkMessage):
    """Response to a NetworkMessagesRequest containing pending messages.

    Returns a list of messages that were waiting to be delivered to the requester.

    Attributes:
        messages: List of pending NetworkMessage objects.
        type: Always set to NetworkMessageType.MESSAGES_RESPONSE.
    """
    messages: List[NetworkMessage] = Field(default=[])
    type:     NetworkMessageType   = Field(default=NetworkMessageType.MESSAGES_RESPONSE)


class TicketTraceResponse(NetworkMessage):
    """Response indicating a ticket has been traced through the network.

    Reports that a ticket passed through an agent on its way to the destination.
    Used for tracking ticket routing through peers.

    Attributes:
        tckuuid: UUID of the ticket being traced.
        hop_time: Timestamp when this hop was recorded.
        network_ticket_type: Type of the original network ticket.
        type: Always set to NetworkMessageType.TICKET_TRACE_RESPONSE.
    """
    tckuuid:             str                = Field()
    hop_time:            float              = Field(default_factory=time)
    network_ticket_type: NetworkMessageType = Field()
    type:                NetworkMessageType = Field(default=NetworkMessageType.TICKET_TRACE_RESPONSE)

    @property
    def hop(self) -> Hop:
        """Returns a Hop object representing this trace response for ticket tracing."""
        return Hop(
            hop_time=self.hop_time,
            agtuuid=self.src,
            type_str=str(self.network_ticket_type)
        )


class NetworkTicket(NetworkMessage):
    """A ticket for asynchronous message delivery across the network.

    Wraps a control form with network metadata for delivery to peers.
    Supports tracing the path through multiple agents.

    Attributes:
        tckuuid: Unique ticket UUID for identification and tracking.
        error: Optional error message if processing failed.
        create_time: Timestamp when the ticket was created.
        service_time: Time in seconds taken to service the ticket.
        tracing: Whether to record hops through the network.
        form: The wrapped control form being delivered, discriminated by its
              `type` field so it always deserializes to the correct subtype.
        type: Ticket type (TICKET_REQUEST or TICKET_RESPONSE).
    """
    tckuuid:      str             = Field(default_factory=get_uuid_str)
    error:        str | None      = Field(default=None)
    create_time:  float | None    = Field(default=None)
    service_time: float | None    = Field(default=None)
    tracing:      bool            = Field(default=False)

    form: Union[
        CreatePeer,
        DiscoverPeer,
        GetPeers,
        GetRoutes,
        SyncProcess,
        WriteFile,
        LoadFile,
        GetConfig,
        Benchmark,
        CreateUserKey,
        GetKeyMetadata
    ] = Field(discriminator='type')

    type: Literal[
        NetworkMessageType.TICKET_REQUEST,
        NetworkMessageType.TICKET_RESPONSE
    ] = Field(default=NetworkMessageType.TICKET_REQUEST)
