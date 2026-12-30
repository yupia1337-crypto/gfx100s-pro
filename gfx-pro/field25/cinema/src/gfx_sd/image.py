"""中文模块说明：由用户提供的原厂DAT重建地址化RAM映像，使用标准库和四线程。"""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import struct


class FirmwareImage:
    """中文类说明：按固定机型配方提取原厂段，再应用已验证的冷启动调整。"""

    def __init__(self, path, config):
        """方法说明：在输入边界核对一次原厂版本摘要，并取得反相后的更新容器。"""
        raw = path.read_bytes()
        if len(raw) != config['source_bytes'] or hashlib.sha256(raw).hexdigest() != config['source_sha256']:
            model = config.get('model', '未知机型')
            fw = config.get('firmware', '未知版本')
            fname = config.get('filename', '原厂DAT')
            raise ValueError(f'请提供配置对应的{model} {fw}原厂{fname}')
        self.data = raw.translate(bytes.maketrans(bytes(range(256)), bytes(255 - value for value in range(256))))
        self.config = config

    def extract(self, region):
        """方法说明：按DAT来源提取一段原始数据或method-4压缩段。"""
        start = region['dat_offset']
        if region['compression'] == 'raw':
            end = start + region['decoded_size']
            if start < 0 or end > len(self.data):
                raise ValueError(f'原始段越界：dat_offset={start:#x}, size={region["decoded_size"]:#x}')
            return region['address'], self.data[start:end]
        if start < 0 or start + 20 > len(self.data):
            raise ValueError(f'method-4段头越界：dat_offset={start:#x}')
        unpacked, packed, _, _, _ = struct.unpack_from('<5I', self.data, start)
        if packed < 20 or packed > region['size'] or start + packed > len(self.data):
            raise ValueError(f'method-4压缩长度越界：packed={packed:#x}, slot={region["size"]:#x}')
        if unpacked != region['decoded_size']:
            raise ValueError(f'method-4解包声明长度与配置不符：{unpacked:#x} != {region["decoded_size"]:#x}')
        body = memoryview(self.data)[start + 20:start + packed]
        result = bytearray()
        position = 0
        while position < len(body):
            command = body[position]
            position += 1
            if command < 0x80:
                if position + command > len(body):
                    raise ValueError('method-4字面量越界')
                result.extend(body[position:position + command])
                position += command
            else:
                if position >= len(body):
                    raise ValueError('method-4回溯指令截断')
                second = body[position]
                position += 1
                distance = ((command & 0x7F) << 4) | (second >> 4)
                length = second & 15
                if length and (distance == 0 or distance > len(result)):
                    raise ValueError(f'method-4回溯距离非法：distance={distance}, output={len(result)}')
                for _ in range(length):
                    result.append(result[-distance])
        if len(result) != unpacked:
            raise ValueError('method-4解包长度与原厂段头不符')
        return region['address'], result

    def ram(self):
        """方法说明：四线程提取独立段，在零初始化映像上恢复本机地址和冷启动接点。"""
        image = bytearray(self.config['ram_bytes'])
        with ThreadPoolExecutor(max_workers=4) as pool:
            for address, data in pool.map(self.extract, self.config['regions']):
                if address < 0 or address + len(data) > len(image):
                    raise ValueError(f'段写入RAM越界：address={address:#x}, size={len(data):#x}')
                image[address:address + len(data)] = data
        for edit in self.config['base_edits']:
            address = edit['address']
            data = bytes.fromhex(edit['data'])
            if address < 0 or address + len(data) > len(image):
                raise ValueError(f'冷启动补丁越界：address={address:#x}, size={len(data):#x}')
            if 'old' in edit:
                expected = bytes.fromhex(edit['old'])
                actual = bytes(image[address:address + len(expected)])
                if len(expected) != len(data) or actual != expected:
                    raise ValueError(
                        f'冷启动补丁原字节不匹配@{address:#x}：期望{edit["old"]}，实际{actual.hex()}'
                    )
            image[address:address + len(data)] = data
        return image
