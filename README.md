# Sukashi

![Platform](https://img.shields.io/badge/platform-Windows-0078D6?logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)

**Altキー2回連打**で、開いているウィンドウをふわっと透過し、背後のデスクトップアイコンへ即座にアクセスできるWindows常駐ユーティリティです。

## 動作イメージ

```mermaid
flowchart LR
    A[通常状態<br/>ウィンドウ操作中] -->|Alt × 2 連打| B[フェード透過<br/>クリック透過 ON]
    B -->|デスクトップアイコンを<br/>ダブルクリック| C[ファイル・アプリ起動]
    C -->|自動解除| A
    B -->|Alt / Esc キー| A
    style A fill:#0078D6,color:#fff,stroke:#005A9E
    style B fill:#FF8C00,color:#fff,stroke:#CC7000
    style C fill:#2E7D32,color:#fff,stroke:#1B5E20
```

## 主な特徴

* **ワンアクションでデスクトップへアクセス**: `Alt` を2回連打すると、最小化されていないウィンドウがゆっくり半透明になり、マウス操作が背後のデスクトップへ透過（クリックスルー）します。
* **シームレスな自動復帰**: デスクトップアイコンをダブルクリックしてファイルやアプリを開くと、自動で透過が解除されます。
* **誤爆防止機能**: `Alt + Tab` によるウィンドウ切り替えや長押し操作を判別し、意図しない透過を防ぎます。
* **タスクトレイ常駐**: コンソール画面なしでバックグラウンド動作します。トレイアイコンの色（通常：青 / 透過中：オレンジ）で状態を一目で確認できます。

## 操作方法

| 操作 | 動作 |
| --- | --- |
| **`Alt` × 2回連打** | ウィンドウを透過（透過モード ON） |
| **デスクトップアイコンをダブルクリック** | アイコンを実行して透過を解除 |
| **`Alt`（1回）または `Esc**` | 透過を解除（透過モード OFF） |
| **タスクトレイアイコンを右クリック** | 手動での透過切り替え / アプリの終了 |

## セットアップ（Pythonから実行する場合）

### 1. 必要なライブラリのインストール

```powershell
pip install pywin32 pynput pystray pillow

```

### 2. 起動

```powershell
pythonw desktop_peek.pyw

```

※ `.pyw` ファイルをダブルクリックすることでも、コンソール画面なしで起動できます。

## 単一の `.exe` ファイル化とスタートアップ登録

### exeのビルド

```powershell
pip install pyinstaller
python -m PyInstaller --onefile --noconsole --name AltPeek desktop_peek.pyw

```

ビルドが完了すると、`dist\AltPeek.exe` が生成されます。

### Windows起動時の自動実行

1. `Win + R` を押し、`shell:startup` と入力して Enter。
2. `AltPeek.exe` のショートカットを作成し、開いたスタートアップフォルダに配置。

## カスタマイズ

`desktop_peek.pyw` 冒頭の定数を変更することで、好みに合わせて挙動を調整できます。

```python
DOUBLE_TAP_INTERVAL = 0.4    # Alt連打の許容間隔（秒）
TRANSPARENT_ALPHA = 35       # 透過時の不透明度（0:完全透明 〜 255:不透明）
FADE_DURATION = 0.25         # 透過にかける時間（秒）
FADE_STEPS = 12              # フェードの滑らかさ（ステップ数）

```

## 注意事項

* タスクマネージャーなど**管理者権限で起動しているウィンドウ**は、通常権限で起動した本アプリからは透過できません。これらも対象にしたい場合は、本アプリを管理者として実行してください。

```

<FollowUp label="GitHubにリポジトリを公開する際、不要なビルドファイル（build/やdist/）を除外するための .gitignore も作成しますか？" query="このPython＋PyInstallerプロジェクト用の .gitignore ファイルを作成してください。"/>

```
