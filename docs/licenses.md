# 출처와 라이선스

## 이 프로젝트의 라이선스

**MIT**입니다. 전문은 저장소 맨 위의 `LICENSE`에 있습니다. 이 프로젝트에서 만든 것, 곧 코드와 문서에 적용됩니다.

함께 들어 있는 다른 사람의 것(시험용 MIDI, 미리듣기의 SoundFont, 악보의 글꼴, GitHub 아이콘)은 아래에 적힌 각자의 라이선스를 그대로 따릅니다. 이 프로젝트에 넣거나 받아 쓰는 것은 상업적 사용과 재배포가 허용된 것만 고릅니다(MIT, BSD, Apache-2.0, CC0, CC BY, 퍼블릭 도메인, 글꼴은 SIL OFL). 새로 들어오는 것은 들어올 때 이 문서에 적습니다.

## 다른 곳에서 온 것

### 프로그램을 쓸 때 필요한 것

| 무엇 | 어디에 쓰나 | 라이선스 | 어떻게 오나 |
|---|---|---|---|
| uv (Astral) | Python과 패키지 설치, 실행 | Apache-2.0 / MIT | 미리 설치 (`run.bat`이 없으면 방법을 알려 줌) |
| Python 3.12 | 실행 환경 | PSF-2.0 | uv가 받음 |
| mido | MIDI 파일 읽기 | MIT | uv가 PyPI에서 |
| NumPy | 분리 엔진의 계산 | BSD-3-Clause (배포 파일에 함께 든 것: 0BSD, MIT, Zlib, CC0-1.0) | uv가 PyPI에서 |
| ONNX Runtime (onnxruntime) | 학습해 둔 모델을 이 컴퓨터에서 실행 | MIT (배포 파일에 함께 든 다른 사람의 코드는 그 안의 `ThirdPartyNotices.txt`에 적힌 각자의 라이선스: 대부분 MIT·BSD·Apache-2.0이고, Eigen은 MPL-2.0) | uv가 PyPI에서 |
| packaging | mido와 ONNX Runtime이 데려옴 | Apache-2.0 / BSD-2-Clause | uv가 PyPI에서 |
| FlatBuffers (flatbuffers) | ONNX Runtime이 데려옴 | Apache-2.0 | uv가 PyPI에서 |
| Protocol Buffers (protobuf) | ONNX Runtime이 데려옴 | BSD-3-Clause | uv가 PyPI에서 |
| uv_build (Astral) | uv가 이 프로그램을 설치할 때 쓰는 빌드 도구(uv와 같은 곳에서 나옴) | Apache-2.0 / MIT | uv가 PyPI에서 |

정확한 버전은 `uv.lock`에 있습니다. ONNX Runtime은 Windows(x64·ARM64), macOS 14 이상의 Apple Silicon, Linux(x64·ARM64, glibc 2.28 이상)용 배포 파일만 있어서, `pyproject.toml`은 그 컴퓨터들에서만 ONNX Runtime을 설치하게 적어 두었습니다. 그 밖의 컴퓨터(인텔 Mac 등)에서는 ONNX Runtime 없이 설치되고, 프로그램은 학습한 모델 대신 규칙 엔진으로 나눕니다. 다만 glibc가 2.28보다 오래된 Linux와 glibc 대신 musl을 쓰는 Linux(Alpine 같은 것)는 설치 조건으로 가려낼 수 없습니다. 그런 컴퓨터도 조건은 지나므로 uv가 ONNX Runtime을 설치하려 하지만, 맞는 배포 파일이 없어서 설치가 멈춥니다(uv가 그렇다고 말함). 그래서 그런 컴퓨터에서는 규칙 엔진으로라도 돌지 못하고, 지금은 설치가 되지 않습니다(`uv sync --dry-run --python-platform x86_64-unknown-linux-musl`로 이 컴퓨터에서 확인한 것). 라이선스는 설치된 패키지가 스스로 밝힌 것(메타데이터)을 옮겨 적었고, `uv.lock`에 있는 패키지가 이 문서에 빠져 있으면 테스트(`tests/test_licences.py`)가 알려 줍니다.

### 저장소에 들어 있는 것

| 무엇 | 출처 | 라이선스 |
|---|---|---|
| `samples/`의 MIDI 12개 | Mutopia Project, OpenScore String Quartets. 파일마다의 출처는 `samples/SOURCES.md`. OpenScore의 네 곡은 MuseScore Studio 4.7.7(GPL-3.0)로 악보를 MIDI로 바꾼 것이고, MuseScore 자체는 저장소에 들어 있지 않습니다 | 퍼블릭 도메인 / CC0-1.0 |
| `models/separator.onnx`, `models/separator.json` (분리 엔진의 학습한 모델과 그 설명, 약 10MB) | 이 프로젝트에서 만든 것입니다. `research/`에서 아래 "학습과 평가에 쓰는 자료"의 OpenScore String Quartets(CC0-1.0)와 OpenScore Orchestra(CC0-1.0) 악보로 학습했고, MusicNet(CC-BY-4.0)은 학습에 쓰지 않았습니다. 학습에 쓴 자료와 그 라이선스, 학습 명령은 `models/separator.json`에도 적혀 있습니다 | MIT (프로그램과 같음) |
| `soundfonts/MuseScore_General.sf3` (미리듣기의 "SoundFont" 소리, 40MB) | MuseScore_General v0.2 (2020-05-13), `ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/`에서 받은 그대로입니다(SHA-256 `5b85b6c2c61d10b2b91cddd41efcce7b25cd31c8271d511c73afafbef20b6fa3`). FluidR3 (Frank Wen, 2000–02) → FluidR3Mono (Michael Cowgill, 2014–17) → MuseScore_General (S. Christian Collins, 2018–19), Temple Blocks: Ethan Winer, Drumline Cymbals: Michael Schorsch | MIT. 저작권 표시와 라이선스 전문은 같은 폴더의 `MuseScore_General_License.md`, 설명은 `MuseScore_General_Readme.md` |
| `web/fonts/Bravura.woff2` (악보 칸이 음표·음자리표·쉼표를 그리는 음악 글꼴, 323,416바이트) | Bravura (Steinberg Media Technologies GmbH). `github.com/steinbergmedia/bravura`의 `redist/woff/`에 있는 파일을 고치지 않고 이름도 그대로 넣었습니다(SHA-256 `e68df66446e3ffa6f474ce9eb2949e938102406f12d8f40ad8754398c50f55d4`) | SIL Open Font License 1.1. 저작권 표시와 라이선스 전문은 같은 폴더의 `web/fonts/Bravura-OFL.txt`. "Bravura"는 지정 글꼴 이름(Reserved Font Name)이어서, 고친 글꼴은 이 이름으로 낼 수 없습니다. 글꼴만 따로 팔 수는 없고, 프로그램과 함께 나눠 줄 수는 있습니다 |
| 화면 오른쪽 위의 GitHub 아이콘 (`web/index.html` 안의 SVG) | GitHub의 Octicons (`github.com/primer/octicons`)의 mark-github | MIT, Copyright (c) 2026 GitHub Inc. (허락 문구는 이 저장소의 `LICENSE`와 같은 MIT 전문입니다.) GitHub의 로고이며, GitHub 저장소로 가는 링크에만 씁니다 |

### 학습과 평가에 쓰는 자료

`research/`에서만 쓰고, 프로그램에는 들어가지 않습니다. 받는 곳은 `research/fetch_data.py`뿐이고, 받은 것은 `research/data/raw/`에 두며 git에는 넣지 않습니다. 파일마다의 주소, 크기, SHA-256은 `research/manifests/`의 목록에 적혀 있어서, 누가 받아도 같은 파일입니다.

| 자료 | 출처와 고정한 것 | 라이선스와 그 글이 있는 자리 | 쓰임 |
|---|---|---|---|
| OpenScore String Quartets | `github.com/OpenScore/StringQuartets`, 커밋 `2614b0b2958dd1ce3f52e172a43e5f4d0e29570f`. 악보(.mxl) 196개와 작품 표(`corpus.tsv`, `scores.tsv`) | CC0-1.0. 받은 `LICENSE.txt`("released under Creative Commons Zero (CC0)") | 현악 4중주의 파트별 음으로 학습 자료와 시험 자료를 만듦 |
| OpenScore Orchestra (Hauptstimme 저장소 안) | `github.com/MarkGotham/Hauptstimme`, 커밋 `9309b15c44b8e1e8c5ebce5b88173a16f72dd243`. 악보(.mxl) 96개와 작품 표(`composers.tsv`, `scores.tsv`, `sets.tsv`). **주석 파일(`_melody.mxl`, `_part_relations.csv` 등, CC BY-SA)은 받지 않습니다** | 악보는 CC0-1.0: 받은 `README.md`의 "Licence" 절("Scores: CC0 1.0 Universal"). 받은 `LICENSE`(MIT)는 그 저장소의 코드에 대한 것 | 관현악 속 현악 파트(콘트라베이스 포함)로 학습 자료와 시험 자료를 만듦 |
| MusicNet의 참조 MIDI | Zenodo 기록 `5120004`의 `musicnet_midis.tar.gz`와 `musicnet_metadata.csv`(큰 소리 파일은 받지 않음). 목록의 SHA-256은 받을 때 Zenodo가 알려 주는 md5와 맞춰 본 뒤 적었음 | CC-BY-4.0(Zenodo 기록에 적힘). 출처 표시가 필요함: Thickstun, Harchaoui, Kakade, "Learning Features of Music from Scratch" (ICLR 2017) | 따로 둔 시험 자료(학습에 쓰지 않음) |

### 연구 환경(`research/`)의 패키지

`research/pyproject.toml`에 적힌 것들입니다. 버전은 `research/uv.lock`에 있습니다. `train` 묶음은 평소에는 설치되지 않고, 신경망을 학습할 때 `--group train`으로 설치합니다.

| 무엇 | 어디에 쓰나 | 라이선스 | 묶음 |
|---|---|---|---|
| NumPy, mido | 프로그램과 같음(위의 표) | BSD-3-Clause, MIT | 기본 |
| pytest | `research/`의 테스트 | MIT | dev |
| partitura | 악보 읽기를 두 번째 방법으로 견주어 보는 데 | Apache-2.0 | dev |
| PyTorch (torch) | 학습 | BSD-3-Clause (배포 파일이 밝힌 것 전체: Apache-2.0, Apache-2.0 WITH LLVM-exception, BSD-2-Clause, BSD-3-Clause, BSL-1.0, MIT) | train |
| ONNX (onnx) | 학습한 모델을 파일로 내보냄 | Apache-2.0 | train |
| onnxscript | torch가 모델을 내보낼 때 씀 | MIT | train |
| ONNX Runtime (onnxruntime) | 내보낸 모델을 확인 (프로그램과 같음) | MIT | train |

이것들이 데려오는 것은 아래와 같습니다. 기본 묶음은 프로그램과 그것이 데려오는 것(위의 "프로그램을 쓸 때 필요한 것")뿐입니다.

| 무엇 | 누가 데려오나 | 라이선스 | 묶음 |
|---|---|---|---|
| lxml, SciPy (scipy) | partitura | BSD-3-Clause | dev |
| xmlschema, elementpath, lark | partitura | MIT | dev |
| typing_extensions | partitura (train 묶음에서는 torch와 onnx도) | PSF-2.0 (Python과 같은 라이선스) | dev, train |
| iniconfig, pluggy | pytest | MIT | dev |
| Pygments (pygments) | pytest | BSD-2-Clause | dev |
| colorama | pytest가 Windows에서 | BSD-3-Clause | dev |
| filelock, setuptools | torch | MIT | train |
| fsspec, Jinja2, MarkupSafe, NetworkX (networkx) | torch | BSD-3-Clause | train |
| SymPy (sympy), mpmath | torch | BSD | train |
| Triton (triton) | torch, Linux에서만 | MIT | train |
| ml_dtypes, onnx-ir | onnx, onnxscript | Apache-2.0 | train |

`train` 묶음은 PyTorch와 함께 NVIDIA의 CUDA 실행 라이브러리도 데려옵니다. Linux에서는 `nvidia-cublas`처럼 `nvidia-`로 시작하는 패키지들과 `cuda-toolkit`, `cuda-bindings`, `cuda-pathfinder`로 따로 오고, Windows에서는 PyTorch의 배포 파일 안에 들어 있습니다. 이것들은 대부분 MIT·BSD·Apache가 아니라 NVIDIA 자신의 라이선스 조건을 따릅니다. 학습할 때만 이 컴퓨터에 설치되고, 프로그램과 함께 나눠 주지 않습니다.

### 개발에만 쓰는 것

프로그램은 이것들을 쓰지 않고, 테스트를 돌릴 때만 씁니다(`run.bat`으로 실행하면 uv가 pytest와 그 딸린 것들도 함께 설치하기는 합니다).

| 무엇 | 어디에 쓰나 | 라이선스 |
|---|---|---|
| pytest | Python 테스트 | MIT |
| iniconfig, pluggy | pytest가 데려옴 | MIT |
| Pygments (pygments) | pytest가 데려옴 | BSD-2-Clause |
| colorama | pytest가 Windows에서 데려옴 | BSD-3-Clause |
| pytest-xdist | Python 테스트를 여러 코어에서 함께 돌림 (`-n auto`) | MIT |
| execnet | pytest-xdist가 데려옴 | MIT |
| Node.js | 화면의 순수 부분 테스트 (`node --test`) | MIT 외 |
