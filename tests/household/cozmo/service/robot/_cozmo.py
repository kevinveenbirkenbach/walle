from __future__ import annotations

import json
import math
import threading
import time
from collections import Counter
from collections.abc import Callable
from functools import partial

from pycozmo import protocol_encoder as wire
from pycozmo.charger_handling import TURN_SCALE
from pycozmo.conn import Connection
from pycozmo.event import EvtPacketReceived
from pycozmo.robot import RobotStatusFlag as Flag

from . import _lens as lens
from ._cable import Cable
from ._world import Bend, Joint, Step, World, wrap

GRAVITY = 9810.0
LEAN = math.radians(6.0)
ARM, PIVOT, LOWEST = 66.0, 45.0, 32.0
TICK = 0.005
REPORTS = 1 / 30
PICTURES = 1 / 15
CHUNK = 1000
FIRMWARE = {"version": 2381, "git-rev": "simulated", "build": "SIMULATED"}


def _arm_angle(height: float) -> float:
    return math.asin((height - PIVOT) / ARM)


def _without_connection(handler: Callable[[wire.Packet], None], _: Connection, packet: wire.Packet) -> None:
    handler(packet)


class SimulatedCozmo:
    def __init__(self, world: World) -> None:
        self.world = world
        self.voltage = 4.0
        self.head = Joint(0.0, 0.0)
        self.arm = Joint(_arm_angle(LOWEST), _arm_angle(LOWEST))
        self.slow_origin = 0.0
        self.encoding = wire.ImageEncoding.JPEGMinimizedGray
        self.streaming = self.light = False
        self.pictures = 0
        self.last_picture = 0.0
        self.sound = bytearray()
        self.screen = b""
        self.received: Counter[str] = Counter()
        self._reporting = False
        self._enabled = 0
        self._image_id = 0
        self._frame, self._origin = 0, 0
        self._base = (0.0, 0.0, 0.0)
        self._quit = threading.Event()
        self._conn = Connection(("127.0.0.1", 0), server=True)
        self.cable = Cable(self._conn.sock.getsockname())
        self._listen()
        self._conn.start()
        self._thread = threading.Thread(target=self._live, daemon=True)
        self._thread.start()

    def wake(self) -> None:
        self.cable.plugged.set()

    def cut(self) -> None:
        self.cable.plugged.clear()

    def close(self) -> None:
        self._quit.set()
        self._thread.join()
        self._conn.stop()
        self.cable.close()

    def lift(self) -> None:
        with self.world.lock:
            self.world.lifted = True

    def put_down(self, x: float, y: float, degrees: float) -> None:
        with self.world.lock:
            self.world.place(x, y, degrees)
            self.world.lifted = False

    def carry(self, x: float, y: float) -> None:
        """Args:
            x: where it stands down again, in mm; its wheels never turned, so it still reports the old place.
            y: where it stands down again, in mm.
        """
        with self.world.lock:
            self._base = (self._base[0] + x - self.world.x, self._base[1] + y - self.world.y, self._base[2])
            self.world.place(x, y, math.degrees(self.world.heading))
            self.world.lifted = False

    def push(self, x: float, y: float, noticed: bool) -> None:
        with self.world.lock:
            self.world.x, self.world.y = self.world.x + x, self.world.y + y
            self._base = (self._base[0] + x, self._base[1] + y, self._base[2])
            for step in self.world.path:
                step.x, step.y = step.x + x, step.y + y
        if noticed:
            self._conn.send(wire.RobotDelocalized())

    @property
    def lift_height(self) -> float:
        return PIVOT + ARM * math.sin(self.arm.value)

    def _listen(self) -> None:
        self._waiting: list[wire.Packet] = []
        handlers = {
            wire.Connect: self._on_connect,
            wire.Disconnect: self._on_disconnect,
            wire.Enable: self._on_enable,
            wire.SetOrigin: self._on_origin,
            wire.SyncTime: self._on_sync,
            wire.StopAllMotors: self._on_stop,
            wire.EnableStopOnCliff: self._on_cliff_stop,
            wire.AppendPathSegLine: self._waiting.append,
            wire.AppendPathSegArc: self._waiting.append,
            wire.AppendPathSegPointTurn: self._waiting.append,
            wire.ExecutePath: self._on_execute,
            wire.EnableCamera: self._on_camera,
            wire.LightStateCenter: self._on_light,
            wire.SetHeadAngle: self._on_head,
            wire.SetLiftHeight: self._on_lift,
            wire.NvStorageOp: self._on_storage,
            wire.OutputAudio: lambda packet: self.sound.extend(packet.samples),
            wire.DisplayImage: self._on_screen,
        }
        self._conn.add_handler(EvtPacketReceived, lambda packet: self.received.update([type(packet).__name__]))
        for kind, handler in handlers.items():
            self._conn.add_handler(kind, partial(_without_connection, handler))

    def _on_connect(self, _: wire.Packet) -> None:
        self._enabled, self._reporting, self.streaming, self.light = 0, False, False, False
        self._conn.send(wire.HardwareInfo())
        self._conn.send(wire.FirmwareSignature(signature=json.dumps(FIRMWARE)))

    def _on_disconnect(self, _: wire.Packet) -> None:
        self._reporting = self.streaming = False
        self.world.stop()

    def _on_enable(self, _: wire.Packet) -> None:
        self._enabled += 1
        if self._enabled == 2:
            self._conn.send(wire.BodyInfo(serial_number=1, body_hw_version=5, body_color=2))

    def _on_origin(self, packet: wire.SetOrigin) -> None:
        threading.Timer(self.slow_origin, self._set_origin, [packet]).start()

    def _set_origin(self, packet: wire.SetOrigin) -> None:
        with self.world.lock:
            self._base = (self.world.x, self.world.y, self.world.heading)
            self._frame, self._origin = packet.pose_frame_id, packet.pose_origin_id

    def _on_sync(self, _: wire.Packet) -> None:
        self._reporting = True

    def _on_light(self, packet: wire.LightStateCenter) -> None:
        self.light = any(state.on_color for state in packet.states)

    def _on_cliff_stop(self, packet: wire.EnableStopOnCliff) -> None:
        self.world.stop_on_edge = packet.enable

    def _to_world(self, x: float, y: float) -> tuple[float, float]:
        c, s = math.cos(self._base[2]), math.sin(self._base[2])
        return self._base[0] + c * x - s * y, self._base[1] + s * x + c * y

    def _on_stop(self, _: wire.Packet) -> None:
        self.world.stop()
        self.head.stop()
        self.arm.stop()

    def _on_execute(self, packet: wire.ExecutePath) -> None:
        for part in self._waiting:
            self.world.follow(self._step(packet.event_id, part))
        self._waiting.clear()

    def _step(self, event_id: int, part: wire.Packet) -> Step | Bend:
        if isinstance(part, wire.AppendPathSegLine):
            x, y = self._to_world(part.to_x, part.to_y)
            return Step(event_id, x, y, None, part.speed_mmps)
        if isinstance(part, wire.AppendPathSegArc):
            x, y = self._to_world(part.center_x, part.center_y)
            angle = self._base[2] + part.start_angle_rad
            return Bend(event_id, x, y, part.radius_mm, angle, part.sweep_rad, part.speed_mmps)
        return Step(event_id, 0.0, 0.0, wrap(self._base[2] + part.angle_rad), part.speed_mmps)

    def _on_camera(self, packet: wire.EnableCamera) -> None:
        self.streaming = packet.image_send_mode == wire.ImageSendMode.Stream

    def _on_head(self, packet: wire.SetHeadAngle) -> None:
        self.head.go(packet.angle_rad, packet.max_speed_rad_per_sec)

    def _on_lift(self, packet: wire.SetLiftHeight) -> None:
        self.arm.go(_arm_angle(packet.height_mm), packet.max_speed_rad_per_sec)

    def _on_storage(self, packet: wire.NvStorageOp) -> None:
        data = lens.calibration()
        self._conn.send(
            wire.NvStorageOpResult(tag=packet.tag, length=len(data), op=packet.op, result=0, data=tuple(data))
        )

    def _on_screen(self, packet: wire.DisplayImage) -> None:
        self.screen = bytes(packet.image)

    def _live(self) -> None:
        reached = time.perf_counter()
        next_report = next_picture = reached
        while not self._quit.wait(TICK):
            now = time.perf_counter()
            while reached < now and not self._quit.is_set():
                step = min(TICK, now - reached)
                reached += step
                self._drive(step)
                self.head.tick(step)
                self.arm.tick(step)
                self._report_paths()
                if self._reporting and reached >= next_report:
                    next_report = reached + REPORTS
                    self._conn.send(self._state())
            if self.streaming and now >= next_picture:
                next_picture = now + PICTURES
                self._send_picture()

    def _drive(self, seconds: float) -> None:
        with self.world.lock:
            before = self.world.heading
            self.world.tick(seconds)
            if self.world.speed == 0.0:
                unnoticed = wrap(self.world.heading - before) * (1 - 1 / TURN_SCALE)
                self._base = (*self.world.swing(*self._base[:2], unnoticed), self._base[2] + unnoticed)
                self.world.misjudge(unnoticed)

    def _report_paths(self) -> None:
        with self.world.lock:
            ended, self.world.ended = self.world.ended, []
        for event_id, completed in ended:
            self._conn.send(wire.PathFollowingEvent(event_id=event_id, event_type=2 if completed else 1))

    def _status(self) -> int:
        world = self.world
        flags = {
            Flag.IS_PICKED_UP: world.lifted,
            Flag.IS_ON_CHARGER: world.on_charger,
            Flag.IS_CHARGING: world.on_charger,
            Flag.CLIFF_DETECTED: world.edge,
            Flag.ARE_WHEELS_MOVING: world.rolling,
        }
        return sum(flag for flag, raised in flags.items() if raised)

    def _state(self) -> wire.RobotState:
        with self.world.lock:
            world = self.world
            dx, dy = world.x - self._base[0], world.y - self._base[1]
            c, s = math.cos(self._base[2]), math.sin(self._base[2])
            side = -world.spin * 22.5
            lean = LEAN if world.tilted else 0.0
            return wire.RobotState(
                pose_frame_id=self._frame,
                pose_origin_id=self._origin,
                pose_x=dx * c + dy * s,
                pose_y=dy * c - dx * s,
                pose_angle_rad=wrap(world.heading - self._base[2]),
                lwheel_speed_mmps=world.speed + side,
                rwheel_speed_mmps=world.speed - side,
                head_angle_rad=self.head.value,
                lift_angle_rad=self.arm.value,
                accel_x=GRAVITY * math.sin(lean),
                accel_y=GRAVITY if world.tipped else 0.0,
                accel_z=0.0 if world.tipped else GRAVITY * math.cos(lean),
                battery_voltage=self.voltage,
                status=self._status(),
                cliff_data_raw=(0, 0, 0, 0),
            )

    def _send_picture(self) -> None:
        self.pictures += 1
        self.last_picture = time.perf_counter()
        self._image_id += 1
        with self.world.lock:
            picture = lens.photograph(self.world, self.head.value)
        data = lens.pack(picture)
        chunks = [data[start : start + CHUNK] for start in range(0, len(data), CHUNK)]
        for number, chunk in enumerate(chunks):
            self._conn.send(
                wire.ImageChunk(
                    image_id=self._image_id,
                    image_encoding=self.encoding.value,
                    image_resolution=wire.ImageResolution.QVGA.value,
                    image_chunk_count=len(chunks),
                    chunk_id=number,
                    data=tuple(chunk),
                )
            )
