"""中文模块说明：按配置组合冻结模块或声明式校验补丁，执行严格机型/固件版本硬锁。"""

import json

from .film_art import FilmArtwork


class FeatureModules:
    """中文类说明：区分二进制差分模块与声明式原字节核验补丁，防止跨机型误刷。"""

    def __init__(self, root):
        """方法说明：所有源代码与差分均相对于当前仓库目录定位。"""
        self.root = root

    def apply(self, image, enabled, assemble=False, config=None):
        """方法说明：依次合入所选模块；跨机型/跨版本立即拒绝。"""
        applied = []
        target_model = config.get('model') if config else None
        target_firmware = config.get('firmware') if config else None
        for name in enabled:
            module = json.loads((self.root / f'assets/modules/{name}.json').read_text('utf-8'))
            mod_model = module.get('model', 'GFX100S')
            mod_fw = module.get('firmware', '2.13')
            if target_model and (mod_model != target_model or mod_fw != target_firmware):
                raise ValueError(
                    f'防砖拦截：模块 {name} 仅适用于 {mod_model} {mod_fw}，'
                    f'严禁应用于 {target_model} {target_firmware}！'
                )
            if any(dependency not in applied for dependency in module.get('requires', [])):
                raise ValueError(f'{name}所需的前置模块为{module["requires"]}')

            if module.get('kind') == 'patches':
                for patch in module['patches']:
                    address = patch['address']
                    old_bytes = bytes.fromhex(patch['old'])
                    new_bytes = bytes.fromhex(patch['data'])
                    if len(old_bytes) != len(new_bytes):
                        raise ValueError(f'模块{name}补丁@{address:#x}新旧长度不一致')
                    if address < 0 or address + len(new_bytes) > len(image):
                        raise ValueError(f'模块{name}补丁越界：address={address:#x}, size={len(new_bytes):#x}')
                    actual = bytes(image[address:address + len(old_bytes)])
                    if actual != old_bytes:
                        raise ValueError(
                            f'模块{name}原字节核验失败@{address:#x}（{patch.get("note", "")}）：'
                            f'期望{old_bytes.hex()}，实际{actual.hex()}'
                        )
                    image[address:address + len(new_bytes)] = new_bytes
            else:
                for check in module.get('checks', []):
                    c_addr = check['address']
                    c_old = bytes.fromhex(check['old'])
                    if c_addr < 0 or c_addr + len(c_old) > len(image):
                        raise ValueError(f'模块{name}前置核验越界：address={c_addr:#x}')
                    actual = bytes(image[c_addr:c_addr + len(c_old)])
                    if actual != c_old:
                        raise ValueError(
                            f'模块{name}原字节核验失败@{c_addr:#x}（{check.get("note", "")}）：'
                            f'期望{c_old.hex()}，实际{actual.hex()}'
                        )
                payload = (self.root / module['payload']).read_bytes()
                if module['output_bytes'] > len(image):
                    image.extend(bytes(module['output_bytes'] - len(image)))
                for address, offset, size in module['records']:
                    if address < 0 or address + size > len(image) or offset < 0 or offset + size > len(payload):
                        raise ValueError(f'模块{name}差分记录越界：address={address:#x}, offset={offset:#x}, size={size:#x}')
                    image[address:address + size] = payload[offset:offset + size]
                if name == 'fc':
                    if target_model and (target_model != 'GFX100S' or target_firmware != '2.13'):
                        raise ValueError('FC Q图稿地址仅适用于GFX100S 2.13')
                    FilmArtwork.fit_fc_quick(image)
                elif 'fc_quick_address' in module:
                    FilmArtwork.fit_fc_quick(image, address=module['fc_quick_address'])
            applied.append(name)
        count = self.assemble(image, enabled, config=config) if assemble else 0
        return image, dict(enabled=applied, reassembled=count)

    def assemble(self, image, enabled, config=None):
        """方法说明：用Keystone重汇编60份已定位ARM片段，并保持各片段原有代码槽。"""
        if config and (config.get('model') != 'GFX100S' or config.get('firmware') != '2.13'):
            raise ValueError('当前ARM源片段仅对应GFX100S 2.13地址，拒绝用于其他机型')
        from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM
        assembler = Ks(KS_ARCH_ARM, KS_MODE_ARM)
        entries = json.loads((self.root / 'assets/modules/assembly.json').read_text('utf-8'))
        count = 0
        for entry in entries:
            if entry['module'] not in enabled:
                continue
            source = (self.root / entry['source']).read_text('utf-8')
            source = '\n'.join(line for line in source.splitlines() if not line.lstrip().startswith('@'))
            code = bytes(assembler.asm(source, addr=entry['address'])[0])
            if len(code) > entry['bytes']:
                raise ValueError(f'{entry["source"]}超出当前代码槽；请同步调整模块布局')
            image[entry['address']:entry['address'] + len(code)] = code
            count += 1
        return count
