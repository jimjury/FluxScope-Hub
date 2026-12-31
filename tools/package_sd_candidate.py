"""Package tested full USB images and a public synthetic SD starter. No stable release writes."""
import hashlib,json,os,shutil
from pathlib import Path
from prepare_sd_card import prepare
ROOT=Path(__file__).resolve().parents[1]
out=ROOT/'candidate';out.mkdir(exist_ok=True)
for profile in ('rndis','ncm'):
 source=ROOT/'dist'/('FluxScope-Hub-'+profile+'.bin')
 data=source.read_bytes()
 if not data or len(data)>16*1024**2 or data[0]!=0xe9:raise ValueError('Invalid full USB image: '+source.name)
 shutil.copyfile(source,out/source.name)
ready=ROOT/'sd-starter'
prepare(ready,[ROOT/'runtime/site/demo/processed.csv'],[ROOT/'runtime/site/demo/model.flux.json'])
(ready/'README.txt').write_text('公开合成演示资源，不是真实实验，不代表模型精度。将 fluxscope 文件夹复制到 SD 卡根目录。\n',encoding='utf-8')
shutil.make_archive(str(out/'FluxScope-SD-Example'),'zip',ready)
shutil.copytree(ROOT/'docs/hardware/sd-module',out/'docs/hardware/sd-module',dirs_exist_ok=True)
shutil.copyfile(ROOT/'docs/SD_CARD_GUIDE_CN.md',out/'docs/SD_CARD_GUIDE_CN.md')
version=(ROOT/'firmware/VERSION').read_text().strip()
manifest={'component':'esp32','version':version,'commit':os.environ['GITHUB_SHA'],'channel':'candidate','hardware_verified':False,'flash_address':'0x0','flash_size':'16MB','board':'HW-678A ESP32-S3 N16R8','sd_card':'2GB FAT16/FAT32','files':{}}
for path in sorted(out.rglob('*')):
 if path.is_file():manifest['files'][path.relative_to(out).as_posix()]={'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
(out/'candidate-build.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
(out/'SHA256SUMS').write_text(''.join(v['sha256']+'  '+k+'\n' for k,v in manifest['files'].items()),encoding='ascii')
(out/'开始使用.txt').write_text('ESP32 SD 功能候选 V'+version+'\n提交：'+os.environ['GITHUB_SHA']+'\n\n真实板卡尚未验收。先备份固件与配置。\nWin10/11 通常选 FluxScope-Hub-rndis.bin；另提供 NCM 镜像。\n使用现有烧录器手动选择完整镜像，ESP32-S3、16MB、地址0x0。USB 完整镜像可能覆盖 NVS，需重新配网。\n此包不包含无线 OTA 安装清单，不要把完整镜像当作 OTA 应用。\n接线与 SD 使用见 docs/SD_CARD_GUIDE_CN.md。演示 ZIP 仅含公开合成资源。\n',encoding='utf-8')
print('Packaged candidate',version,manifest['commit'])
