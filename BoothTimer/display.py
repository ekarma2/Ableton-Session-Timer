"""The link to the Booth Timer Display device, as OSC over UDP on 127.0.0.1,
so nothing leaves this computer. If the device isn't in the set, packets go
nowhere and nothing breaks.

  script -> device (DISPLAY_PORT):  /booth/<field> <string or int>
  device -> script (CONTROL_PORT):  /booth/pause 1|0   (the Pause button)
"""

import socket
import struct


def _pad(data):
    return data + b"\0" * (4 - len(data) % 4)


def osc_message(address, *args):
    tags = ","
    payload = b""
    for arg in args:
        if isinstance(arg, bool) or isinstance(arg, int):
            tags += "i"
            payload += struct.pack(">i", int(arg))
        elif isinstance(arg, float):
            tags += "f"
            payload += struct.pack(">f", arg)
        else:
            tags += "s"
            payload += _pad(str(arg).encode("utf-8"))
    return _pad(address.encode("utf-8")) + _pad(tags.encode("ascii")) + payload


def decode_osc(packet):
    """(address, [args]) for a plain OSC message; raises ValueError if malformed."""

    def read_str(i):
        end = packet.index(b"\0", i)
        return packet[i:end].decode("utf-8"), (end // 4 + 1) * 4

    try:
        address, i = read_str(0)
        tags, i = read_str(i)
        args = []
        for tag in tags[1:]:
            if tag == "i":
                args.append(struct.unpack(">i", packet[i:i + 4])[0])
                i += 4
            elif tag == "f":
                args.append(struct.unpack(">f", packet[i:i + 4])[0])
                i += 4
            elif tag == "s":
                value, i = read_str(i)
                args.append(value)
            else:
                raise ValueError("unsupported OSC type %r" % tag)
    except (IndexError, struct.error, UnicodeDecodeError) as e:
        raise ValueError(str(e))
    return address, args


def clock_text(seconds):
    seconds = int(seconds)
    return "%d:%02d:%02d" % (seconds // 3600, seconds // 60 % 60, seconds % 60)


class DisplaySender(object):
    def __init__(self, port, host="127.0.0.1"):
        self._target = (host, port)
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setblocking(False)

    def send(self, fields):
        """fields: [(name, value)] -> one /booth/<name> message each."""
        for name, value in fields:
            try:
                self._sock.sendto(osc_message("/booth/" + name, value), self._target)
            except OSError:
                pass  # nothing listening, or the network stack is busy

    def close(self):
        try:
            self._sock.close()
        except OSError:
            pass


class ControlReceiver(object):
    """Messages from the device's buttons, read without blocking."""

    def __init__(self, port, host="127.0.0.1"):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind((host, port))
        self._sock.setblocking(False)

    def poll(self):
        messages = []
        for _ in range(32):  # a bounded drain: never stalls Live
            try:
                packet = self._sock.recv(1024)
            except OSError:  # BlockingIOError: nothing waiting
                break
            try:
                messages.append(decode_osc(packet))
            except ValueError:
                continue
        return messages

    def close(self):
        try:
            self._sock.close()
        except OSError:
            pass
