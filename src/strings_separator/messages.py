"""What the server says to the person at the page, in the page's language.

Each entry is the same sentence in Korean, English and Japanese (LANGUAGES gives the order); a
word in braces is filled in where it is said. The command line speaks English and has nothing
to do with these.
"""

LANGUAGES = ("ko", "en", "ja")

TEXT = {
    # requests
    "request.bad": ("처리할 수 없는 요청입니다", "The request cannot be handled", "処理できないリクエストです"),
    "request.not_json": ("처리할 수 없는 요청입니다 (JSON이 아닙니다)", "The request cannot be handled (it is not JSON)",
                         "処理できないリクエストです（JSONではありません）"),
    "request.no_length": ("처리할 수 없는 요청입니다 (길이가 적혀 있지 않습니다)", "The request cannot be handled (it does not say its length)",
                          "処理できないリクエストです（長さが書かれていません）"),
    "request.too_large": ("요청이 너무 큽니다", "The request is too large", "リクエストが大きすぎます"),
    "request.unknown": ("그런 요청은 없습니다", "There is no such request", "そのようなリクエストはありません"),
    "request.elsewhere": ("이 서버는 자기 화면에서 온 요청에만 답합니다", "This server answers requests from its own page only",
                          "このサーバーは自分の画面からのリクエストにだけ答えます"),
    "server.error": ("서버 안에서 오류가 났습니다 ({why})", "An error occurred in the server ({why})", "サーバー内でエラーが起きました（{why}）"),
    # opening
    "midi.unreadable": ("{name}: MIDI 파일로 읽을 수 없습니다", "{name}: cannot be read as a MIDI file", "{name}: MIDIファイルとして読み込めません"),
    "midi.format2": ("{name}: MIDI 형식 2(서로 독립된 시퀀스의 파일)는 다룰 수 없습니다",
                     "{name}: MIDI format 2 (a file of independent sequences) is not supported",
                     "{name}: MIDIフォーマット2（独立したシーケンスのファイル）は扱えません"),
    "midi.smpte": ("{name}: SMPTE 시간 방식의 MIDI 파일은 다룰 수 없습니다", "{name}: a MIDI file with SMPTE time is not supported",
                   "{name}: SMPTE時間方式のMIDIファイルは扱えません"),
    "midi.no_notes": ("{name}: 음이 든 트랙이 없습니다", "{name}: no track has notes", "{name}: ノートのあるトラックがありません"),
    "midi.not_a_file": ("{name}: 파일이 아닙니다(장치나 폴더입니다)", "{name}: is not a file (it is a device or a folder)",
                        "{name}: ファイルではありません（デバイスかフォルダーです）"),
    "midi.too_large": ("{name}: MIDI 파일이라기에는 너무 큰 파일입니다", "{name} is too large to be a MIDI file",
                       "{name}: MIDIファイルにしては大きすぎます"),
    "file.cannot_read": ("{name}: 읽을 수 없습니다 ({why})", "{name}: cannot be read ({why})", "{name}: 読み込めません（{why}）"),
    # a state that cannot be used
    "state.shape": ("프로젝트 상태의 모양이 맞지 않습니다", "The project state has the wrong shape", "プロジェクトの状態の形式が正しくありません"),
    "state.source": ("프로젝트 상태가 이 파일에 없는 소스 트랙을 가리킵니다", "The project state names a source track this file does not have",
                     "プロジェクトの状態がこのファイルにないソーストラックを指しています"),
    "state.instrument": ("프로젝트 상태에 알 수 없는 악기가 있습니다", "The project state names an instrument that is not known",
                         "プロジェクトの状態に不明な楽器があります"),
    "state.target": ("프로젝트 상태의 타겟 트랙이 맞지 않습니다", "A target track of the project state is wrong",
                     "プロジェクトの状態のターゲットトラックが正しくありません"),
    "state.other": ("other 타겟 트랙은 하나만 둘 수 있습니다", "Only one target track may be other", "other のターゲットトラックは1つだけです"),
    "state.range": ("프로젝트 상태의 음역이 맞지 않습니다", "A range of the project state is wrong", "プロジェクトの状態の音域が正しくありません"),
    "state.note": ("프로젝트 상태가 이 파일에 없는 음을 가리킵니다", "The project state names a note this file does not have",
                   "プロジェクトの状態がこのファイルにないノートを指しています"),
    # a name that cannot be saved under
    "save.empty": ("파일 이름이 비어 있습니다", "The file name is empty", "ファイル名が空です"),
    "save.characters": ("파일 이름에 쓸 수 없는 글자가 있습니다: {characters} (폴더는 저장 폴더 칸에 적으세요)",
                        "The file name has characters that cannot be used: {characters} (the folder goes into the folder box)",
                        "ファイル名に使えない文字があります: {characters}（フォルダは保存フォルダ欄に入力してください）"),
    "save.extension": ("파일 이름이 확장자뿐입니다", "The file name is only an extension", "ファイル名が拡張子だけです"),
    "save.source": ("원본 파일과 같은 이름입니다. 원본은 덮어쓰지 않습니다. 다른 이름을 적으세요",
                    "That is the source file's name. The source is never written over: give another name",
                    "元のファイルと同じ名前です。元のファイルは上書きしません。別の名前を入力してください"),
    "save.no_folder": ("저장 폴더가 없습니다", "The folder to save into is not there", "保存先のフォルダがありません"),
    "save.unplaced": ("아직 배치되지 않은 음이 있습니다. 먼저 Render를 눌러 배치한 뒤 저장하세요",
                      "Some notes have not been placed yet: press Render first, then save",
                      "まだ配置されていないノートがあります。先に Render を押してから保存してください"),
    "save.cannot_write": ("{name}: 저장할 수 없습니다 ({why})", "{name}: cannot be saved ({why})", "{name}: 保存できません（{why}）"),
    # auto-arrange with safe, not done: the notes the engine would still send to other, by reason (each
    # reason only when there are such notes, joined by auto.unsafe.and; out of range is out of the range
    # of every track chosen, which an instrument not chosen may hold); then how many of them no instrument
    # may take at all, when there are any; that auto-arrange stopped after trying as many steps of the two
    # extends as it tries at most (count), when it did, or else that larger numbers in the two extends may
    # seat more of them, when they would let a further step be tried; and, when it is known, the divisi
    # that would seat the notes that lack a seat. (The clauses follow the sentence, a space before each in
    # Korean and English.)
    "auto.unsafe": ("safe: 자동 구성을 하지 않았습니다. 이대로라면 {reasons} other로 갑니다.",
                    "safe: auto-arrange was not done. As it is, notes would go to other: {reasons}.",
                    "safe: 自動構成を行いませんでした。このままでは{reasons}、otherに配置されます。"),
    "auto.unsafe.short": ("음 {count}개가 놓일 자리가 없어서", "{count} for lack of a seat", "ノート{count}個は置き場所がなく"),
    "auto.unsafe.out_of_range": ("음 {count}개가 고른 트랙들의 음역을 벗어나서", "{count} out of range for every track chosen",
                                 "ノート{count}個は選んだトラックの音域を外れ"),
    "auto.unsafe.pinned": ("음 {count}개가 지정된 악기에 놓을 수 없어서", "{count} that cannot go on the instrument they are fixed to",
                           "ノート{count}個は指定の楽器に置けず"),
    "auto.unsafe.and": (", ", ", ", "、"),
    "auto.unsafe.hopeless": (" 그 가운데 음 {count}개는 어느 악기도 받을 수 없어서 어떤 설정으로도 놓이지 않습니다.",
                             " No instrument can take {count} of them, so no setting seats those.",
                             "そのうちノート{count}個はどの楽器も受け取れないため、どの設定でも置けません。"),
    "auto.unsafe.stopped": (" 자동 구성은 divisi를 올리거나 트랙을 더해 보는 일을 {count}번 하고 멈췄습니다.",
                            " Auto-arrange stopped after {count} tries at raising a divisi or adding a track.",
                            "自動構成は divisi を上げるかトラックを足す試みを{count}回行ったところで止めました。"),
    "auto.unsafe.extend": (" divisi extend to나 track extend to의 수를 늘리면 더 놓일 수 있습니다.",
                           " Larger numbers in divisi extend to or track extend to may seat more of them.",
                           "divisi extend to か track extend to の数を増やすと、さらに置ける場合があります。"),
    "auto.unsafe.hint": (" divisi가 {divisi}이면 자리가 없던 음이 모두 놓입니다.",
                         " With a divisi of {divisi} every note that lacked a seat has one.",
                         "divisi を {divisi} にすると、置き場所のなかったノートがすべて置けます。"),
    # (the kept work of a piece that is there but cannot be read: the piece is not opened. The way out
    # is said: try again, or remove the file the work is kept in (never the piece: the two are never
    # named alike) and the piece opens as new.)
    "session.cannot_read": ("이 곡의 작업 상태를 지금은 읽을 수 없습니다 ({why}). 잠시 뒤에 다시 열어 보세요. "
                            "그래도 읽을 수 없으면, 이 곡의 작업을 기억해 둔 파일을 지우면 곡이 처음 상태로 열립니다: {file}",
                            "The work kept for this piece cannot be read just now ({why}). Try again in a moment; "
                            "if it still cannot be read, removing the file the work is kept in opens the piece as new: {file}",
                            "この曲の作業状態を今は読めません（{why}）。少し待ってからもう一度開いてください。"
                            "それでも読めない場合は、この曲の作業を保存してあるファイルを削除すると、曲が最初の状態で開きます: {file}"),
    "session.cannot_write": ("작업 내용을 저장할 수 없습니다 ({why})", "The work cannot be kept ({why})", "作業内容を保存できません（{why}）"),
    # (a save of the work on a piece refused: what is kept was changed elsewhere since this page opened
    # the piece. Nothing more is kept from this page; its work goes on, and a result file is saved as ever.)
    "session.elsewhere": ("이 화면에서 곡을 연 뒤에 다른 창에서 이 곡의 작업이 바뀌었습니다. 그래서 여기서 하는 작업은 이제 기억해 두지 않습니다. "
                          "기억해 둔 작업에서 이어 가려면 곡을 다시 여세요.",
                          "The work on this piece was changed in another window since this page opened it, so what is done here "
                          "is no longer kept. Open the piece again to go on from what is kept.",
                          "この画面で曲を開いた後に、別のウィンドウでこの曲の作業が変わりました。そのため、ここでの作業はもう保存しません。"
                          "保存してある作業から続けるには、曲をもう一度開いてください。"),
    # (a save refused: a newer version of the program wrote what is kept for the piece; it is left as it is)
    "session.newer": ("이 곡에 기억해 둔 작업은 이 프로그램의 더 새로운 버전이 쓴 것입니다. 이 버전은 그 작업을 그대로 두고, 이 곡의 작업을 기억해 두지 않습니다.",
                      "The work kept for this piece was written by a newer version of the program. This version leaves it as it "
                      "is and keeps nothing for this piece.",
                      "この曲の保存してある作業は、このプログラムの新しいバージョンが書いたものです。このバージョンはそれをそのままにし、"
                      "この曲の作業は保存しません。"),
}


def say(key: str, language: str = "ko", **values) -> str:
    """The sentence of that key in a language (Korean for a language that is none of the three)."""
    place = LANGUAGES.index(language) if language in LANGUAGES else 0
    return TEXT[key][place].format(**values)
