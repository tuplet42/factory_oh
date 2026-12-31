import math
import struct
import serial


def packet(cmd, ctrl=0, payload=b""):
    body = bytes([cmd, ctrl]) + payload

    return (
        b"\xaa\xaa"
        + bytes([len(body)])
        + body
        + bytes([-sum(body) % 256])
    )


def receive(port, cmd):
    head = port.read(3)

    if (
        len(head) != 3
        or head[:2] != b"\xaa\xaa"
        or not 2 <= head[2] <= 128
    ):
        raise ValueError("Magician header/timeout")

    body = port.read(head[2] + 1)

    if (
        len(body) != head[2] + 1
        or body[0] != cmd
        or sum(body) % 256
    ):
        raise ValueError("Magician checksum or response ID")

    return body[2:-1]


class USB:
    def __init__(self, port):
        self.port = serial.Serial(
            port,
            115200,
            timeout=0.35,
            write_timeout=0.25
        )

    def call(self, cmd, ctrl=0, data=b""):
        self.port.write(packet(cmd, ctrl, data))
        return receive(self.port, cmd)

    def pose(self):
        pose = struct.unpack("<8f", self.call(10))[:4]

        if not all(math.isfinite(x) for x in pose):
            raise ValueError("Invalid pose")

        return pose

    def close(self):
        self.port.close()