# タスクトレイ常駐アプリ

## 機能

1. `Alt + PrintScreen` でアクティブウィンドウのスクリーンショットを保存
2. デュアルディスプレイ検出時にモニター2の配置を切り替え
3. モニター1の解像度を切り替え

モニター1 = Windows のメインディスプレイ  
モニター2 = もう一方のディスプレイ

トレイアイコンは左クリック・右クリックのどちらでもメニューを表示する。

## 設定ファイル

exe / py と同じフォルダーに `config.json` を配置する。存在しない場合は自動作成する。

| キー | 説明 |
|---|---|
| `screenshot_dir` | 保存フォルダー。空欄なら「ピクチャ\Screenshots」 |
| `file_name_format` | ファイル名。strftime 書式。`{ms}` はミリ秒3桁に置換 |
| `layouts` | 配置の選択肢。`name` = メニュー表示名 |
| `monitor2` | モニター1から見たモニター2の位置（`left` / `right` / `top` / `bottom`） |
| `resolutions` | モニター1の解像度の選択肢（`width`, `height`） |
| `current_layout` | 現在の配置（`layouts` の `name`） |
| `current_resolution` | 現在の解像度（`"幅x高さ"`） |

JSON を直接編集した場合も自動で再読み込みし、メニューと画面に反映する。

## トレイアイコンの優先順

1. exe / py と同じフォルダーの `icon.png`
2. exe に埋め込んだ `icon.png`
3. コードで描くデフォルトのアイコン

## 必要ライブラリ

```bash
pip install pystray pillow
```

## exe 化

```bash
pyinstaller --onefile --noconsole --icon icon.ico --add-data "icon.png;." --hidden-import pystray._win32 tasktray_tool.py
```
