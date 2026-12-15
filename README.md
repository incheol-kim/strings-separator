# Strings Separator

MIDI 파일에서 몇 개의 트랙에 뭉쳐 입력된 현악 스케치의 음들을 파트(violin 1, violin 2, viola, cello, contrabass)별 트랙으로 나눠 주는 프로그램입니다.

**아직 만드는 중입니다.** 지금은 화면에서 곡을 열고, 나누고, 들어 보고, 저장하는 데까지 됩니다.

```
run.bat 곡.mid           (macOS·Linux: ./run.sh 곡.mid)
```

`run.bat` 뒤에 파일을 쓰는 대신, 파일을 `run.bat` 위로 끌어다 놓아도 됩니다. 파일 없이 `run.bat`만 실행하면 빈 화면이 열리고, 거기서 파일을 열 수 있습니다. 서버가 켜진 채 남았으면 `kill.bat 5959`처럼 포트를 적어서 끝냅니다(`kill.bat list 5959`는 켜진 서버를 보여 줍니다).

처음 실행할 때 [uv](https://docs.astral.sh/uv/)가 Python과 필요한 패키지를 받습니다. uv가 없으면 `run.bat`이 설치 방법을 알려 줍니다. 지금 설치가 되는 곳은 Windows(x64·ARM64), macOS 14 이상의 Apple Silicon, Linux(x64·ARM64)입니다.

- 라이선스: MIT (`LICENSE`). 다른 곳에서 온 것과 그 라이선스는 `docs/licenses.md`.
- 시험 곡의 출처: `samples/SOURCES.md`.

이 문서는 임시입니다. 프로그램이 완성되면 사용법과 함께 한국어·영어·일본어로 다시 씁니다.
