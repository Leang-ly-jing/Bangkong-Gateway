#tag, value
#taglengthvalue
from binascii import crc_hqx


def tlv(tag: str, value: str):
    return f"{tag}{len(value):02}{value}"

def crc(text: str) -> str:
    return f"{crc_hqx(text.encode('utf-8'), 0xFFFF):04X}"