"""中文模块说明：依据FujiMod固定版模板重定位原厂DDR初始化，并安装XP4快速加载器。"""

import hashlib
import json
import struct
import zlib

FLASH_APERTURE_BYTES = 0x08000000
FAST_READ_OFFSET = 0x2000
FAST_READ_TEMPLATE = 0x4000
DDR_SETUP_STACK = 0x400
PACKED_STAGE_LIMIT = 0x2000
ELEVATED_WORKSPACE_THRESHOLD = 0x04800000
ELEVATED_WORKSPACE_ADDR = 0x0A300000
TOPAZ_GPIO_BASE = 0xFFF41000
EARLY_LED_MODELS = {
    ('GFX100', '5.12'): (0x0162136C, 0x0000A5DC),
    ('GFX100S', '2.13'): (0x015B356C, 0x0000A6D8),
}


class SdLoader:
    """中文类说明：复用FujiMod GPL-2.0-only加载程序和布局，完整保留上游XP4防错校验。"""

    def __init__(self, root, config):
        """方法说明：读取仓库自带的固定版模板，取得本机启动配方。"""
        self.assets = root / 'third_party/fujimod'
        self.config = config
        self.layout = json.loads((self.assets / 'sd-boot-v1-xp4-loader.generated.json').read_text('utf-8'))['ffinit']
        self.symbols = self.layout['symbols']

    @staticmethod
    def immediate(word, value):
        """方法说明：替换ARM MOVW／MOVT的16位立即数字段。"""
        return (word & ~0x000F0FFF) | ((value & 0xF000) << 4) | (value & 0xFFF)

    @staticmethod
    def branch(site, target, link=False):
        """方法说明：编码当前SRAM范围内的ARM相对跳转并校验26位偏移边界。"""
        delta = target - site - 8
        if delta % 4 != 0 or not (-(1 << 25) <= delta < (1 << 25)):
            raise ValueError(f'ARM分支偏移越界：site={site:#x}, target={target:#x}')
        return (0xEB000000 if link else 0xEA000000) | ((delta >> 2) & 0xFFFFFF)

    def build(self, inverted, payload):
        """方法说明：从DAT提取DDR设置和头部，严格按FujiMod xp4.rs校验并重定位寄存器表。"""
        setup, api = self.config['setup'], self.config['file_api']
        template = (self.assets / 'sd-boot-v1-xp4-loader.generated.bin').read_bytes()
        dat_off = setup['dat_offset']
        active_size = setup['active_size']
        slot_size = setup['slot_size']
        flash_aperture = setup['flash_aperture']
        if slot_size <= 0 or slot_size > FLASH_APERTURE_BYTES or active_size > slot_size or flash_aperture + FLASH_APERTURE_BYTES > (1 << 32):
            raise ValueError('无效的XP4 setup Flash窗口参数')
        if dat_off < 0 or dat_off + active_size > len(inverted):
            raise ValueError('XP4 setup区间超出DAT长度')
        prefix = inverted[dat_off:dat_off + active_size]
        if 'active_sha256' in setup and hashlib.sha256(prefix).hexdigest() != setup['active_sha256']:
            raise ValueError('XP4 setup active_sha256校验失败，拒绝继续构建')

        update_end = flash_aperture + min(len(inverted) - dat_off, FLASH_APERTURE_BYTES)

        def is_update_storage(value):
            return flash_aperture <= value < update_end

        header_count = struct.unpack_from('<I', prefix, 0x14)[0]
        if header_count > 0xFD:
            raise ValueError(f'无效的XP4 BootROM头操作计数：{header_count}')
        for index in range(header_count):
            encoded = struct.unpack_from('<I', prefix, 0x18 + index * 8)[0]
            if (encoded & 3) != 3 and is_update_storage(encoded & ~3):
                raise ValueError(f'XP4头操作#{index}访问内部Flash地址：{encoded:#x}')

        code_off = setup['code_offset']
        code_size = setup['code_size']
        cont_off = setup['continuation_offset']
        if code_off < 0 or code_off + code_size > len(prefix):
            raise ValueError('DDR设置代码区间越界')
        code = prefix[code_off:code_off + code_size]
        if 'code_sha256' in setup and hashlib.sha256(code).hexdigest() != setup['code_sha256']:
            raise ValueError('DDR设置代码code_sha256校验失败，拒绝继续构建')
        if len(code) < 0xA4 or struct.unpack_from('<I', code, 0)[0] != 0xF1010000:
            raise ValueError('DDR入口指令非预期SETEND BE (0xF1010000)')

        data_start = code_off + code_size
        if not (data_start < cont_off <= len(prefix)) or (data_start % 4) != 0 or (cont_off % 4) != 0:
            raise ValueError('无效的DDR数据表区间或对齐')
        original_data = prefix[data_start:cont_off]
        data = bytearray(original_data)

        if api['load_address'] != setup['linked_sram_base']:
            raise ValueError('File ABI加载地址与DDR链接SRAM基址不一致')
        if api['workspace'] < setup['linked_sram_base']:
            raise ValueError('ROM工作区位于加载基址之前')
        base = api['load_address']
        stack = api['workspace'] & ~0xFFF
        region = base + 0x4000
        if len(code) + 0x1400 >= 0x4000 or stack <= region + 0x1000:
            raise ValueError('DDR代码或栈区与加载器冲突')

        data_address = region + self.symbols['ffinit_setup_data']
        source_data = flash_aperture + data_start
        data_end = flash_aperture + cont_off

        def relocate(value):
            if not (source_data <= value < data_end):
                raise ValueError(f'DDR Flash引用落在已提取数据之外：{value:#x}')
            relocated = data_address + (value - source_data)
            if relocated >= (1 << 32):
                raise ValueError('DDR重定位指针32位溢出')
            return relocated

        for at in range(0, len(data), 4):
            value = struct.unpack_from('<I', original_data, at)[0]
            if not is_update_storage(value):
                continue
            relocated = relocate(value)
            if at < 4:
                raise ValueError('无计数前缀的DDR寄存器表指针')
            count = struct.unpack_from('<I', original_data, at - 4)[0]
            offset = value - source_data
            if count == 0 or count > 0x400 or offset + count * 8 > len(original_data):
                raise ValueError(f'DDR指针非受界寄存器表：at={at:#x}, count={count}')
            for row in range(count):
                reg = struct.unpack_from('<I', original_data, offset + row * 8)[0]
                if not (0xF0000000 <= reg < 0xFFFFF000):
                    raise ValueError(f'DDR寄存器表包含非法MMIO地址：{reg:#x}')
            struct.pack_into('<I', data, at, relocated)

        suffix = template[self.layout['suffix']['offset']:self.layout['suffix']['offset'] + self.layout['suffix']['size']]
        size = 0x4000 + self.symbols['ffinit_setup_data'] + len(data) + len(suffix)
        output = bytearray(((size + 3) & ~3) + 16)
        if base + len(output) > stack - 0x1000:
            raise ValueError('FFINIT长度侵入ROM工作区或栈空间')
        output[:len(code)] = code
        text = self.layout['text']
        output[0x4000:0x4000 + text['size']] = template[text['offset']:text['offset'] + text['size']]
        for index in range(256):
            value = index
            for _ in range(8):
                value = (value >> 1) ^ (0xEDB88320 if value & 1 else 0)
            struct.pack_into('<I', output, 0x4000 + self.symbols['ffinit_crc_table'] + index * 4, value)
        workspace = (len(payload) + 0xFFFF) & ~0xFFFF
        if len(payload) > ELEVATED_WORKSPACE_THRESHOLD:
            workspace = max(workspace, ELEVATED_WORKSPACE_ADDR)
        struct.pack_into('<9I', output, 0x4000 + self.symbols['ffinit_config'],
                         0, len(payload), zlib.crc32(payload) & 0xFFFFFFFF, workspace, api['mount'], api['open'],
                         api['read'], api['close'], data_address)
        header = 0x4000 + self.symbols['ffinit_boot_header']
        output[header:header + 0x800] = prefix[:0x800]
        data_offset = 0x4000 + self.symbols['ffinit_setup_data']
        output[data_offset:data_offset + len(data)] = data
        output[data_offset + len(data):data_offset + len(data) + len(suffix)] = suffix
        for at, kind, value in self.layout['fixups']:
            if value == -1:
                address = stack
            elif value == -2:
                address = base + 4
            else:
                shifted = value + len(data) - 4 if value >= self.symbols['ffinit_setup_data'] + 4 else value
                address = region + shifted
            location = 0x4000 + at
            old = struct.unpack_from('<I', output, location)[0]
            if kind == 2:
                new = address
            elif kind == 43:
                new = self.immediate(old, address)
            elif kind == 44:
                new = self.immediate(old, address >> 16)
            else:
                raise ValueError(f'未知模板重定位类型：{kind}')
            struct.pack_into('<I', output, location, new)

        references = 0
        literals = []
        for at in range(0, len(code), 4):
            low = struct.unpack_from('<I', code, at)[0]
            if flash_aperture <= low < flash_aperture + slot_size:
                literals.append((at, low))
            if (low >> 28) != 15 and (low & 0x0F7F0000) == 0x051F0000:
                disp = low & 0xFFF
                lit = at + 8 + (disp if (low & 0x00800000) else -disp)
                if lit < 0 or lit + 4 > len(code) or (lit % 4) != 0:
                    raise ValueError(f'DDR PC相对字面量越界：at={at:#x}, lit={lit:#x}')
                lit_val = struct.unpack_from('<I', code, lit)[0]
                if is_update_storage(lit_val) and not (lit == 0xA0 and lit_val == setup['continuation_address']):
                    raise ValueError(f'DDR PC相对字面量引用了内部Flash：{lit:#x}->{lit_val:#x}')
            if at + 8 > len(code):
                continue
            high = struct.unpack_from('<I', code, at + 4)[0]
            if (low >> 28 == high >> 28 and (low & 0x0FF00000) == 0x03000000
                    and (high & 0x0FF00000) == 0x03400000 and (low >> 12 & 15) == (high >> 12 & 15)):
                value = ((low >> 4 & 0xF000) | (low & 0xFFF)) | (((high >> 4 & 0xF000) | (high & 0xFFF)) << 16)
                if is_update_storage(value):
                    relocated = relocate(value)
                    struct.pack_into('<2I', output, at, self.immediate(low, relocated), self.immediate(high, relocated >> 16))
                    references += 1
        if references == 0 or literals != [(0xA0, setup['continuation_address'])]:
            raise ValueError(f'DDR setup字面量或数据引用校验失败：refs={references}, literals={literals}')

        struct.pack_into('<I', output, 0, self.branch(0, 0x4000 + self.symbols['ffinit_entry']))
        struct.pack_into('<I', output, 0xA0, region + self.symbols['ffinit_dram_ready'])
        return output

    def fast(self, init, packed_stage=None):
        """方法说明：重定位上游Fast程序，接通多块读、流水CRC和可选紧凑还原表，并完整执行零隙与边界门禁。"""
        layout = json.loads((self.assets / 'sd-boot-v1-xp4-sd-card-fast-read.generated.json').read_text('utf-8'))
        setup, api = self.config['setup'], self.config['file_api']
        base, offset = api['load_address'], FAST_READ_OFFSET
        program = bytearray((self.assets / 'sd-boot-v1-xp4-sd-card-fast-read.generated.bin').read_bytes())
        if layout.get('schema') != 1 or layout.get('size') != len(program):
            raise ValueError('无效的SD快速读取器模板布局')
        if setup['code_size'] + DDR_SETUP_STACK > offset or offset + len(program) > FAST_READ_TEMPLATE:
            raise ValueError('SD快速读取器与DDR设置代码/栈区或模板区重叠')
        if len(init) <= FAST_READ_TEMPLATE or any(init[offset:offset + len(program)]):
            raise ValueError('FFINIT 0x2000零隙已被占用，禁止覆盖安装Fast读取器')

        symbols = {key: base + offset + value for key, value in layout['symbols'].items()}
        for at in layout['fixups']:
            value = struct.unpack_from('<I', program, at)[0]
            if value >= len(program):
                raise ValueError(f'Fast读取器重定位偏移越界：{at:#x}->{value:#x}')
            struct.pack_into('<I', program, at, base + offset + value)

        native = {key: base + 0x4000 + value for key, value in self.symbols.items()}
        config = layout['symbols']['sd_card_fast_read_config']
        if any(program[config:config + 36]):
            raise ValueError('Fast读取器配置槽已被占用')
        workspace = struct.unpack_from('<I', init, 0x4000 + self.symbols['ffinit_config'] + 12)[0]
        scratch = workspace + 0x1000
        if (scratch % 512) != 0 or scratch + 0x4000 > (1 << 32):
            raise ValueError(f'Fast读取器暂存区未512字节对齐或溢出：{scratch:#x}')

        struct.pack_into('<I', init, 0x4000 + self.symbols['ffinit_config'] + 24, symbols['sd_card_fast_read'])
        struct.pack_into('<5I', program, config, 0xFFFC4000, api['read'], scratch,
                         native['ffinit_crc_table'], native['ffinit_config'] + 8)
        for name, target in [('sd_card_fast_read_ffinit_load', 'ffinit_load'),
                             ('sd_card_fast_read_ffinit_enter_ram', 'ffinit_enter_ram')]:
            struct.pack_into('<I', program, layout['symbols'][name], native[target])
        for start, stop, target, replacement, link in [
            ('ffinit_dram_ready', 'ffinit_resume_setup', 'ffinit_load', 'sd_card_fast_read_entry', False),
            ('ffinit_load', 'ffinit_entry', 'ffinit_enter_ram', 'sd_card_fast_read_enter_ram', True)]:
            sites = [
                at for at in range(native[start] - base, native[stop] - base, 4)
                if struct.unpack_from('<I', init, at)[0] == self.branch(base + at, native[target], link)
            ]
            if len(sites) != 1:
                raise ValueError(f'期望在{start}..{stop}内找到唯一分支到{target}，实际找到{len(sites)}处')
            site = sites[0]
            struct.pack_into('<I', init, site, self.branch(base + site, symbols[replacement], link))
        site = native['ffinit_crc32'] - base
        struct.pack_into('<I', init, site, self.branch(base + site, symbols['sd_card_fast_read_crc32']))
        if packed_stage:
            p_addr = packed_stage['address']
            p_hdr = packed_stage['header']
            p_rec = packed_stage['records']
            p_sz = packed_stage['size']
            if not (0 < p_sz <= PACKED_STAGE_LIMIT and p_sz % 32 == 0 and p_addr % 32 == 0
                    and p_hdr % 4 == 0 and p_hdr + 32 <= p_sz and p_rec % 4 == 0 and p_rec <= p_sz):
                raise ValueError(f'无效的紧凑阶段参数：{packed_stage}')
            struct.pack_into('<4I', program, config + 20, p_addr, p_hdr, p_rec, p_sz)
        init[offset:offset + len(program)] = program
        return init

    def verified_green_led_writes(self, stock_ram):
        """方法说明：按机型核验原厂尾部绿/红 LED 描述符与 Port 14 GPIO 记录，返回 10 条 Topaz MMIO 写操作。"""
        key = (self.config.get('model'), self.config.get('firmware'))
        if key not in EARLY_LED_MODELS:
            raise ValueError(f'未登记机型的早亮绿灯 GPIO 校验表：{key}')
        led_desc_addr, gpio_p14_addr = EARLY_LED_MODELS[key]
        pads = []
        for idx in range(2):
            off = led_desc_addr + idx * 20
            kind, pad_id, pol, z0, z1 = struct.unpack_from('<5I', stock_ram, off)
            if kind != 0 or z0 != 0 or z1 != 0 or pol > 1:
                raise ValueError(f'LED 描述符 #{idx} 异常@{off:#x}')
            pads.append((pad_id >> 16, pad_id & 0xFFFF, pol))
        if pads != [(14, 3, 1), (14, 2, 1)]:
            raise ValueError(f'意外的尾部 LED 引脚映射：{pads}')

        ext, mux0, _, ctrl, direction, data = struct.unpack_from('<6I', stock_ram, gpio_p14_addr)
        if (
            (ext & 0x000000F0) != 0
            or ((mux0 >> 16) & 0x00F0) != 0x00F0
            or (mux0 & 0x00F0) != 0
            or ((ctrl >> 16) & 0x000C) != 0x000C
            or ((direction >> 16) & 0x000C) != 0x000C
            or (direction & 0x000C) != 0x000C
            or ((data >> 16) & 0x000C) != 0x000C
        ):
            raise ValueError(f'Port 14 引导 GPIO 记录核验失败@{gpio_p14_addr:#x}')

        writes = []
        for index in (1, 0):
            port, pin, pol = pads[index]
            bit = 1 << pin
            mux_mask = 3 << (2 * (pin % 8))
            gpio = TOPAZ_GPIO_BASE + port * 64
            high = pol if index == 0 else (1 - pol)
            writes.extend([
                (gpio + 24, 3 << (2 * pin), 0),
                (gpio + 12 + 4 * (pin // 8), 0, mux_mask << 16),
                (gpio + 8, 0, (bit << 16) | (ctrl & bit)),
                (gpio, 0, (bit << 16) | (high << pin)),
                (gpio + 4, 0, (bit << 16) | bit),
            ])
        return writes

    def early_led(self, init, stock_ram):
        """方法说明：在 FFINIT 入口处挂接瞬时尾部绿灯程序（5ms 内亮灯反馈，严格核验 SRAM 边界与 MMIO）。"""
        writes = self.verified_green_led_writes(stock_ram)
        layout = json.loads((self.assets / 'early-led-arm.generated.json').read_text('utf-8'))
        prog_bytes = (self.assets / 'early-led-arm.generated.bin').read_bytes()
        cfg, resume = int(layout['config']), int(layout['resume'])
        if (
            layout.get('schema') != 1
            or layout.get('size') != len(prog_bytes)
            or layout.get('capacity') != 24
            or resume + 16 > cfg
            or cfg + 292 > len(prog_bytes)
            or not (1 <= len(writes) <= 24)
            or any(prog_bytes[cfg:cfg + 292])
        ):
            raise ValueError('无效的早亮绿灯模板布局或配置槽已被占用')

        template = (self.assets / 'sd-boot-v1-xp4-loader.generated.bin').read_bytes()
        text_meta = self.layout['text']
        text = template[text_meta['offset']:text_meta['offset'] + text_meta['size']]
        calls = []
        for site in range(self.symbols['ffinit_entry'], self.symbols['ffinit_dram_ready'], 4):
            w = struct.unpack_from('<I', text, site)[0]
            if (w >> 24) == 0xEA:
                raw = w & 0x00FFFFFF
                if raw & 0x00800000:
                    raw -= 0x01000000
                if site + 8 + (raw << 2) == self.symbols['ffinit_prepare']:
                    calls.append(site)
        if len(calls) != 1:
            raise ValueError(f'期望找到唯一 ffinit_prepare 跳转，实际找到 {len(calls)} 处')

        entry = 0x4000 + calls[0]
        api = self.config['file_api']
        base = api['load_address']
        stack = api['workspace'] & ~0xFFF
        limit = (stack - base) - 0x1000
        at = (len(init) + 3) & ~3
        if at + len(prog_bytes) > limit:
            raise ValueError(f'早亮绿灯超出 FFINIT SRAM 安全边界：at={at:#x}, limit={limit:#x}')

        first = struct.unpack_from('<I', init, entry)[0]
        if (first >> 24) != 0xEA:
            raise ValueError(f'FFINIT 入口分支指令异常@{entry:#x}: {first:#010x}')
        raw = first & 0x00FFFFFF
        if raw & 0x00800000:
            raw -= 0x01000000
        offset = entry + 8 + (raw << 2)
        if not (0 <= offset < len(init)):
            raise ValueError('FFINIT 入口分支目标越界')
        target = (base + offset) & 0xFFFFFFFF

        led_prog = bytearray(prog_bytes)
        struct.pack_into('<I', led_prog, cfg, len(writes))
        for i, (addr, clear, value) in enumerate(writes):
            if not (0xF0000000 <= addr < 0xFFFFF000 and (addr & 3) == 0):
                raise ValueError(f'非法早亮绿灯 MMIO 寄存器：{addr:#x}')
            struct.pack_into('<3I', led_prog, cfg + 4 + i * 12, addr, clear, value)
        struct.pack_into('<I', led_prog, resume, 0xE1A00000)
        struct.pack_into('<I', led_prog, resume + 8, target)
        struct.pack_into('<I', led_prog, resume + 12, 0)

        if len(init) < at:
            init.extend(bytes(at - len(init)))
        init.extend(led_prog)
        struct.pack_into('<I', init, entry, self.branch(entry, at, False))
        return init
