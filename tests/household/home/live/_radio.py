import asyncio
import json
import random
from pathlib import Path
from typing import NamedTuple

import zigpy.application
import zigpy.device
import zigpy.endpoint
import zigpy.exceptions
import zigpy.state
import zigpy.types as t
import zigpy.zdo.types as zdo
from zigpy.config import CONF_DEVICE, CONF_DEVICE_PATH

AIR = Path("/config/air.json")
PRESSED = Path("/config/pressed")
BY_HAND = Path("/config/by-hand")
OK, NOT_THERE, NOT_KNOWN = b"\x00", b"\x86", b"\x81"
WRITTEN = {0x02: b"\x04", 0x06: b"\x07"}
MODELS = {
    "lamp": {"type": 0x0100, "in": [0, 3, 4, 6], "mains": True},
    "plug": {"type": 0x0051, "in": [0, 3, 4, 6], "mains": True},
    "smoke": {"type": 0x0402, "in": [0, 1, 3, 0x500], "mains": False},
}


def _text(value: str) -> bytes:
    return b"\x42" + bytes([len(value)]) + value.encode()


def _attributes(kind: str, state: dict) -> dict[tuple[int, int], bytes]:
    return {
        (0, 4): _text("Virtual"),
        (0, 5): _text(kind),
        (0, 7): b"\x30" + (b"\x01" if MODELS[kind]["mains"] else b"\x03"),
        (1, 0x21): b"\x20" + bytes([180]),
        (6, 0): b"\x10" + bytes([state["on"]]),
        (0x500, 0): b"\x30\x01",
        (0x500, 1): b"\x31" + (0x0028).to_bytes(2, "little"),
        (0x500, 2): b"\x19\x00\x00",
    }


class Way(NamedTuple):
    ends: tuple[int, int]
    profile: int
    cluster: int


class Air:
    def __init__(self) -> None:
        self.devices = json.loads(AIR.read_text())

    def save(self) -> None:
        AIR.write_text(json.dumps(self.devices, indent=1))

    def find(self, nwk: int, key: str) -> dict:
        for device in self.devices.values():
            if device["nwk"] == nwk and device["network"] == key:
                return device
        raise zigpy.exceptions.DeliveryError("no device with this network key answers")


def _zdo(device: dict, nwk: int, command: int) -> bytes:
    model, address = MODELS[device["kind"]], nwk.to_bytes(2, "little")
    if command == zdo.ZDOCmd.Node_Desc_req:
        router = model["mains"]
        logical = zdo.LogicalType.Router if router else zdo.LogicalType.EndDevice
        node = zdo.NodeDescriptor(
            logical_type=logical,
            complex_descriptor_available=0,
            user_descriptor_available=0,
            reserved=0,
            aps_flags=0,
            frequency_band=zdo.NodeDescriptor.FrequencyBand.Freq2400MHz,
            mac_capability_flags=0x8E if router else 0x80,
            manufacturer_code=0x1234,
            maximum_buffer_size=82,
            maximum_incoming_transfer_size=82,
            server_mask=0,
            maximum_outgoing_transfer_size=82,
            descriptor_capability_field=0,
        )
        return OK + address + node.serialize()
    if command == zdo.ZDOCmd.Active_EP_req:
        return OK + address + b"\x01\x01"
    if command == zdo.ZDOCmd.Simple_Desc_req:
        simple = zdo.SizePrefixedSimpleDescriptor(
            endpoint=1,
            profile=260,
            device_type=model["type"],
            device_version=1,
            input_clusters=model["in"],
            output_clusters=[],
        )
        return OK + address + simple.serialize()
    return OK


def _read(device: dict, cluster: int, body: bytes) -> bytes:
    known, reply = _attributes(device["kind"], device), b""
    for place in range(0, len(body), 2):
        attribute = body[place : place + 2]
        value = known.get((cluster, int.from_bytes(attribute, "little")))
        reply += attribute + (OK + value if value else NOT_THERE)
    return reply


def _general(device: dict, cluster: int, command: int, values: bytes) -> bytes:
    if command == 0x00:
        return b"\x01" + _read(device, cluster, values)
    if command in WRITTEN:
        return WRITTEN[command] + OK
    return bytes([0x0B, command]) + NOT_KNOWN


def _zcl(device: dict, cluster: int, body: bytes) -> bytes:
    control, rest = body[0], body[3:] if body[0] & 4 else body[1:]
    number, command, values = rest[:1], rest[1], rest[2:]
    if control & 3 == 0:
        return b"\x18" + number + _general(device, cluster, command, values)
    if (cluster, command) == (4, 2):
        return b"\x19" + number + b"\x02\x00\x00"
    if cluster == 6 and command in (0, 1, 2):
        device["on"] = (not device["on"]) if command == 2 else bool(command)
    return b"\x18" + number + bytes([0x0B, command]) + OK


class ControllerApplication(zigpy.application.ControllerApplication):
    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self._stick = Path(config[CONF_DEVICE][CONF_DEVICE_PATH])
        self._open_until = 0.0
        self._watching: asyncio.Task | None = None

    def _load(self) -> dict:
        try:
            return json.loads(self._stick.read_text())
        except (OSError, ValueError) as err:
            raise OSError(f"no stick answers at {self._stick}") from err

    async def _watchdog_feed(self) -> None:
        self._load()

    async def connect(self) -> None:
        self._load()

    async def disconnect(self) -> None:
        if self._watching is not None:
            self._watching.cancel()

    async def load_network_info(self, *, load_devices: bool = False) -> None:
        stick = self._load()
        if stick["network"] is None:
            raise zigpy.exceptions.NetworkNotFormed
        self.state.network_info = zigpy.state.NetworkInfo.from_dict(stick["network"])
        self.state.node_info = zigpy.state.NodeInfo.from_dict(stick["node"])

    async def write_network_info(
        self, *, network_info: zigpy.state.NetworkInfo, node_info: zigpy.state.NodeInfo
    ) -> None:
        stick = self._load()
        own = node_info.ieee == t.EUI64.UNKNOWN
        ieee = t.EUI64.convert(stick["ieee"]) if own else node_info.ieee
        node = node_info.replace(
            nwk=t.NWK(node_info.nwk),
            ieee=ieee,
            model="Stick",
            manufacturer="Virtual",
        )
        partner = network_info.tc_link_key.replace(partner_ieee=ieee)
        network = network_info.replace(tc_link_key=partner)
        stick |= {"network": network.as_dict(), "node": node.as_dict()}
        self._stick.write_text(json.dumps(stick))

    async def reset_network_info(self) -> None:
        self._stick.write_text(json.dumps(self._load() | {"network": None}))

    async def start_network(self) -> None:
        await self.load_network_info()
        node = self.state.node_info
        stick = self.add_device(ieee=node.ieee, nwk=node.nwk)
        stick.node_desc = zdo.NodeDescriptor(
            logical_type=zdo.LogicalType.Coordinator,
            complex_descriptor_available=0,
            user_descriptor_available=0,
            reserved=0,
            aps_flags=0,
            frequency_band=zdo.NodeDescriptor.FrequencyBand.Freq2400MHz,
            mac_capability_flags=0x8E,
            manufacturer_code=0x1234,
            maximum_buffer_size=82,
            maximum_incoming_transfer_size=82,
            server_mask=0,
            maximum_outgoing_transfer_size=82,
            descriptor_capability_field=0,
        )
        stick.manufacturer, stick.model = "Virtual", "Stick"
        if 1 not in stick.endpoints:
            end = stick.add_endpoint(1)
            end.profile_id, end.device_type = 260, 0x0005
            end.status = zigpy.endpoint.Status.ZDO_INIT
        stick.status = zigpy.device.Status.ENDPOINTS_INIT
        self._watching = asyncio.create_task(self._watch())

    async def add_endpoint(self, descriptor: object) -> None:
        pass

    async def force_remove(self, dev: object) -> None:
        pass

    async def permit_with_link_key(self, *_values: object) -> None:
        pass

    async def permit_ncp(self, time_s: int) -> None:
        self._open_until = asyncio.get_running_loop().time() + time_s

    @property
    def _key(self) -> str:
        return str(self.state.network_info.network_key.key)

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(0.1)
            if (
                PRESSED.exists()
                and self._open_until > asyncio.get_running_loop().time()
            ):
                self._join(PRESSED.read_text().strip())
                PRESSED.unlink()
            if BY_HAND.exists():
                self._by_hand(BY_HAND.read_text().strip())
                BY_HAND.unlink()

    def _join(self, ieee: str) -> None:
        air, nwk = Air(), random.randrange(1, 0xFFF0)
        air.devices[ieee] |= {"network": self._key, "nwk": nwk}
        air.save()
        self.handle_join(t.NWK(nwk), t.EUI64.convert(ieee), 0)

    def _by_hand(self, ieee: str) -> None:
        air = Air()
        device = air.devices[ieee]
        device["on"] = not device["on"]
        air.save()
        if device["network"] == self._key:
            report = b"\x18\x01\x0a\x00\x00\x10" + bytes([device["on"]])
            self._hear(device["nwk"], Way((1, 1), 260, 6), report)

    def _hear(self, nwk: int, way: Way, data: bytes) -> None:
        packet = t.ZigbeePacket(
            src=t.AddrModeAddress(addr_mode=t.AddrMode.NWK, address=t.NWK(nwk)),
            src_ep=way.ends[0],
            dst=t.AddrModeAddress(addr_mode=t.AddrMode.NWK, address=t.NWK(0)),
            dst_ep=way.ends[1],
            tsn=data[1],
            profile_id=way.profile,
            cluster_id=way.cluster,
            data=t.SerializableBytes(data),
            lqi=200,
            rssi=-50,
        )
        asyncio.get_running_loop().call_later(0.01, self.packet_received, packet)

    def _who_is(self, body: bytes) -> None:
        nwk = int.from_bytes(body[1:3], "little")
        for ieee, device in Air().devices.items():
            if device["nwk"] == nwk and device["network"] == self._key:
                address = t.EUI64.convert(ieee).serialize()
                data = body[:1] + OK + address + body[1:3]
                self._hear(nwk, Way((0, 0), 0, zdo.ZDOCmd.IEEE_addr_rsp), data)

    async def send_packet(self, packet: t.ZigbeePacket) -> None:
        body, nwk = packet.data.serialize(), packet.dst.address
        if packet.dst.addr_mode != t.AddrMode.NWK or nwk == 0:
            if packet.cluster_id == zdo.ZDOCmd.IEEE_addr_req and packet.dst_ep == 0:
                self._who_is(body)
            return
        air = Air()
        device = air.find(nwk, self._key)
        if packet.dst_ep == 0:
            answer = body[:1] + _zdo(device, nwk, packet.cluster_id)
            cluster = packet.cluster_id | 0x8000
        else:
            answer, cluster = _zcl(device, packet.cluster_id, body), packet.cluster_id
        air.save()
        ends = packet.dst_ep, packet.src_ep
        self._hear(nwk, Way(ends, packet.profile_id, cluster), answer)
