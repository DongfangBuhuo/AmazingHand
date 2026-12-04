"""Read the repository's CANopen dictionary and run a local simulated node."""

import struct
import xml.etree.ElementTree as ET
from pathlib import Path

import can


PROFILE_PATH = Path(__file__).resolve().parent.parent / "project.xdd"
CHANNEL = "amazinghand-canopen"
BITRATE = 500_000
FINGER_PAYLOAD = struct.Struct("<4h")
STANDBY = 0
GESTURE = 1


class HandProfile:
    def __init__(self, node_id=1, path=PROFILE_PATH):
        if not 1 <= node_id <= 127:
            raise ValueError("CANopen 节点号必须在 1～127 之间")
        self.node_id = node_id
        root = ET.parse(path)
        params = {p.get("uniqueID"): p for p in root.findall(".//{*}parameter")}

        def default(uid):
            return params[uid].find("{*}defaultValue").attrib["value"]

        def frame_id(uid):
            value = default(uid).replace(" ", "")
            if value.startswith("$NODEID+"):
                value = int(value.removeprefix("$NODEID+"), 0) + node_id
            else:
                value = int(value, 0)
            return value & 0x7FF

        # These checks keep the application codec tied to the checked-in XDD.
        objects = {obj.get("index"): obj for obj in root.findall(".//{*}CANopenObject")}
        self.finger_names = tuple(objects[f"{index:04X}"].attrib["name"]
                                  for index in range(0x2001, 0x2005))
        for map_index, sub_index in (("1600", 2), ("1A00", 1)):
            count = int(default(f"UID_SUB_{map_index}00"), 0)
            mapping = tuple(int(default(f"UID_SUB_{map_index}{i:02X}"), 0)
                            for i in range(1, count + 1))
            expected = tuple((index << 16) | (sub_index << 8) | 16
                             for index in range(0x2001, 0x2005))
            if mapping != expected:
                raise ValueError(f"project.xdd 的 0x{map_index} 四指映射与上位机不匹配")
            for index in range(0x2001, 0x2005):
                if params[f"UID_SUB_{index:04X}{sub_index:02X}"].find("{*}INT") is None:
                    raise ValueError(f"0x{index:04X}:{sub_index:02X} 必须是 INTEGER16")
        if (int(default("UID_SUB_160100"), 0) != 1
                or int(default("UID_SUB_160101"), 0) != 0x20100008
                or params["UID_OBJ_2010"].find("{*}USINT") is None):
            raise ValueError("project.xdd 的 0x1601 模式映射与上位机不匹配")

        self.target_id = frame_id("UID_SUB_140001")
        self.mode_id = frame_id("UID_SUB_140101")
        self.feedback_id = frame_id("UID_SUB_180001")

    def describe(self, frame):
        if frame.arbitration_id in (self.target_id, self.feedback_id):
            return "  /  ".join(map(str, FINGER_PAYLOAD.unpack(frame.data)))
        if frame.arbitration_id == self.mode_id:
            return "手势模式（1）" if frame.data[0] == GESTURE else "待机（0）"
        return f"启动节点 {self.node_id}"


class VirtualHand:
    """Simulate a node with the mapped PDOs enabled, using two local CAN buses."""

    def __init__(self, profile, host_bus, node_bus):
        self.profile = profile
        self.host = host_bus
        self.node = node_bus
        self.operational = False
        self.mode = STANDBY

    def exchange(self, identifier, data):
        sent = can.Message(arbitration_id=identifier, data=data,
                           is_extended_id=False, check=True)
        self.host.send(sent)
        request = self.node.recv(timeout=0.03)
        if request is None:
            raise can.CanOperationError("模拟节点没有收到报文")
        if request.arbitration_id == 0 and request.data == bytes((1, self.profile.node_id)):
            self.operational = True
        elif request.arbitration_id == self.profile.mode_id and self.operational:
            if len(request.data) == 1 and request.data[0] in (STANDBY, GESTURE):
                self.mode = request.data[0]
        elif request.arbitration_id == self.profile.target_id and self.mode == GESTURE:
            if len(request.data) == FINGER_PAYLOAD.size:
                values = FINGER_PAYLOAD.unpack(request.data)
                if all(0 <= value <= 1000 for value in values):
                    # The simulator reports applied command values; there is no angle sensor.
                    self.node.send(can.Message(arbitration_id=self.profile.feedback_id,
                                               data=FINGER_PAYLOAD.pack(*values),
                                               is_extended_id=False, check=True))
                    return sent, self.host.recv(timeout=0.03)
        return sent, None
