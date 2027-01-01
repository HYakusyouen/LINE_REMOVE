"""LINE_REMOVE WEB: Pygame版のルールを移植したブラウザ版。"""
import json
import random
import copy
import math

BLOCK_COLORS = [
    (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0),
    (255, 128, 0), (255, 0, 255), (0, 255, 255), (180, 180, 180), (0, 180, 0)
]
HAND_COUNT = 4

# ライン消去アニメーションの速度（ミリ秒）
# パソコン版と同じ設定
PLACE_HOLD_MS = 400
LINE_FLASH_MS = 600
LINE_GAP_MS = 200
LINE_MOVE_MS = 450
LINE_SETTLE_MS = 250


def finish_steps(steps):
    """表示なしで処理を最後まで進める（従来の同期API・単体テスト用）。"""
    while True:
        try:
            next(steps)
        except StopIteration as result:
            return result.value


def occupied(cells):
    """ブロックの実際に埋まっている部分を返す。"""
    return [(x, y) for y, row in enumerate(cells)
            for x, value in enumerate(row) if value == 1]


def valid_block(block):
    cells = block["cells"]
    color = int(block["color"])
    if not cells or not cells[0] or not 0 <= color < len(BLOCK_COLORS):
        raise ValueError("ブロックの形・色が不正です")
    if any(len(row) != len(cells[0]) for row in cells) or not occupied(cells):
        raise ValueError("ブロックの形が不正です")
    return {"cells": copy.deepcopy(cells), "color": color}


class Game:
    """盤面・候補・消去ルール（ブラウザを使用しないため単体テスト可能）。"""
    def __init__(self, data, library, conditions=None):
        self.cols, self.rows = int(data["cols"]), int(data["rows"])
        if self.cols < 1 or self.rows < 1:
            raise ValueError("盤面サイズが不正です")
        self.board = [[None] * self.cols for _ in range(self.rows)]
        self.cell_color = tuple(data.get("cell_color", (220,220,220)))
        self.grid_color = tuple(data.get("grid_color", (100,100,100)))
        self.grid_width = max(0, int(data.get("grid_width", 1)))
        self.space_ratio = max(0, min(.2, int(data.get("space", 2)) / max(1, int(data.get("cell", 80)))))
        for source in data.get("placed_blocks", []):
            block = valid_block(source)
            for x, y in occupied(block["cells"]):
                gx, gy = int(source["x"]) + x, int(source["y"]) + y
                if not (0 <= gx < self.cols and 0 <= gy < self.rows):
                    raise ValueError("初期ブロックが盤外です")
                if self.board[gy][gx] is not None:
                    raise ValueError("初期ブロックが重なっています")
                self.board[gy][gx] = block["color"]
        if not isinstance(library, list) or not library:
            raise ValueError("block.json に候補ブロックがありません")
        self.library = [valid_block(b) for b in library]
        self.rotate = bool(data.get("rotate_enabled", data.get("rotate_allowed", False)))
        self.flip = bool(data.get("flip_enabled", data.get("flip_allowed", False)))
        self.limit = int(data.get("time_limit", 120))
        if conditions is not None:
            self.rotate, self.flip, self.limit = conditions
        if self.limit <= 0:
            raise ValueError("制限時間が不正です")
        self.inactive_top = self.inactive_right = self.score = 0
        self.order = []
        self.hand = []
        self.fill_hand()
        self.over = self.clear = False

    def next_block(self):
        if not self.order:
            self.order = list(range(len(self.library)))
            random.shuffle(self.order)
        return copy.deepcopy(self.library[self.order.pop()])

    def fill_hand(self):
        self.hand = [self.next_block() for _ in range(HAND_COUNT)]

    def can_place(self, block, gx, gy):
        for x, y in occupied(block["cells"]):
            nx, ny = gx + x, gy + y
            if not (0 <= nx < self.cols - self.inactive_right and
                    self.inactive_top <= ny < self.rows):
                return False
            if self.board[ny][nx] is not None:
                return False
        return True

    def shifted_position(self, x, y, rows, cols):
        """移動演出と実際の盤面更新で共通の移動先を使用する。"""
        return x - sum(c < x for c in cols), y + sum(r > y for r in rows)

    def shift(self, rows, cols):
        """消えた行より上を下へ、消えた列より右を左へ。空白は維持。"""
        new = [[None] * self.cols for _ in range(self.rows)]
        for y in range(self.rows):
            for x in range(self.cols):
                if self.board[y][x] is not None:
                    nx, ny = self.shifted_position(x, y, rows, cols)
                    new[ny][nx] = self.board[y][x]
        self.board = new
        first = next((y for y, row in enumerate(new)
                      if any(p is not None for p in row)), self.rows)
        last = max((x for row in new for x, p in enumerate(row) if p is not None),
                   default=-1)
        self.inactive_top = min(self.inactive_top + len(rows), max(0, self.rows-3), first)
        self.inactive_right = min(self.inactive_right + len(cols), max(0, self.cols-3),
                                  self.cols-1-last)

    def remove_line_steps(self, placed=()):
        """盤面の各段階を返すジェネレーター。yield 中に描画を続ける。"""
        total = chains = 0
        while True:
            ac = self.cols - self.inactive_right
            rows = [y for y in range(self.inactive_top, self.rows)
                    if all(self.board[y][x] is not None for x in range(ac))]
            cols = [x for x in range(ac)
                    if all(self.board[y][x] is not None
                           for y in range(self.inactive_top, self.rows))]
            if not rows and not cols:
                break

            remove = {(x,y) for y in rows for x in range(ac)}
            remove |= {(x,y) for x in cols for y in range(self.inactive_top,self.rows)}

            # ① 今置いたブロックを黄色枠で表示
            if chains == 0 and placed:
                yield ("placed", PLACE_HOLD_MS, placed)

            chains += 1

            # ② 完成した縦・横ラインを点滅
            yield ("flash", LINE_FLASH_MS, remove)

            # ③ 消去されたセルを空白にする
            for x,y in remove:
                self.board[y][x] = None
            total += len(remove)
            self.score += len(remove)
            yield ("gap", LINE_GAP_MS, None)

            # ④ 残ったピースを下・左に移動するための座標
            moves = []
            for y,row in enumerate(self.board):
                for x,p in enumerate(row):
                    if p is not None:
                        nx,ny = self.shifted_position(x, y, rows, cols)
                        moves.append((x,y,nx,ny,p))
            if any(x != nx or y != ny for x,y,nx,ny,p in moves):
                yield ("move", LINE_MOVE_MS, moves)

            # ⑤ 盤面と封鎖範囲を確定し、次の連鎖へ
            self.shift(rows, cols)
            yield ("settle", LINE_SETTLE_MS, None)

        if total and all(p is None for row in self.board for p in row):
            self.clear = self.over = True
        return total, chains

    def remove_lines(self):
        """従来通り、演出なしで消去処理を完了させる。"""
        return finish_steps(self.remove_line_steps())

    def place_steps(self, index, gx, gy):
        """配置した直後から連鎖終了までを段階的に進める。"""
        if self.over or not self.can_place(self.hand[index], gx, gy):
            return None
        block = self.hand[index]
        placed = [(gx+x,gy+y) for x,y in occupied(block["cells"])]
        for x,y in placed:
            self.board[y][x] = block["color"]
        self.hand[index] = self.next_block()
        return (yield from self.remove_line_steps(placed))

    def place(self, index, gx, gy):
        """従来の同期配置API（表示なし）。"""
        return finish_steps(self.place_steps(index,gx,gy))

    def transform(self, index, rotate):
        block = self.hand[index]
        cells = block["cells"]
        if rotate and self.rotate:
            block["cells"] = [list(row) for row in zip(*cells[::-1])]
            return True
        if not rotate and self.flip:
            block["cells"] = [row[::-1] for row in cells]
            return True
        return False


def format_time(ms):
    if ms is None:
        return "--:--"
    cs = max(0, int(ms)) // 10
    return f"{cs//6000:02d}:{cs//100%60:02d}.{cs%100:02d}"


# ブラウザ版の表示・イベント管理
def browser_main():
    import asyncio
    from js import document, window, fetch, performance, Object
    from pyodide.ffi import create_proxy
    from urllib.parse import quote
    from types import SimpleNamespace

    def el(id):
        return document.getElementById(id)

    # 盤面とブロック置き場を別々のcanvasに描く。
    # その間には通常のHTMLボタン（次の候補）を配置できる。
    canvas = el("board")
    rack = el("rack")
    board_ctx = canvas.getContext("2d")
    rack_ctx = rack.getContext("2d")
    ctx = board_ctx
    proxies = []
    game = None
    library = None
    maps = []
    data = None
    filename = ""
    selected = None
    anchor = (0,0)
    pointer = None
    preview = None
    start = None
    pause_start = None
    best = None
    loading = False
    # アニメーション進行管理
    animation = None
    animation_phase = None
    phase_started = 0
    animation_chain = 0
    bx = by = step = size = 0
    slot_y = 0
    slots = []
    last_canvas_ratio = None
    iphone_input = False

    # スマホではTouchEventが利用できる場合、タッチを専用処理する。
    # それ以外の環境では従来通りPointerEventを使う。
    try:
        native_touch = (int(window.navigator.maxTouchPoints or 0) > 0
                        and hasattr(window, "ontouchstart"))
    except Exception:
        native_touch = False

    def bind(element, event, callback, nonpassive=False):
        proxy = create_proxy(callback)
        proxies.append(proxy)
        if nonpassive:
            options = Object.new()
            options.passive = False
            element.addEventListener(event, proxy, options)
        else:
            element.addEventListener(event, proxy)

    def message(value):
        el("message").textContent = value

    def rgb(color):
        return f"rgb({color[0]},{color[1]},{color[2]})"

    def rect(x,y,w,h,color):
        ctx.fillStyle = color
        ctx.fillRect(x,y,w,h)

    def block_cell(x,y,s,color):
        base = BLOCK_COLORS[color]
        rect(x,y,s,s,rgb(base))
        edge = max(1,s*.12)
        rect(x,y,s,edge,rgb(tuple(min(255,c+70) for c in base)))
        rect(x,y,edge,s,rgb(tuple(min(255,c+70) for c in base)))
        rect(x+s-edge,y,edge,s,rgb(tuple(int(c*.6) for c in base)))
        rect(x,y+s-edge,s,edge,rgb(tuple(int(c*.3) for c in base)))
        ctx.strokeStyle = "#252525"
        ctx.lineWidth = 0.8
        ctx.strokeRect(x,y,s,s)

    def record_key():
        return f"LINE_REMOVE_WEB:{filename}:t{game.limit}:r{int(game.rotate)}:f{int(game.flip)}"

    def read_best():
        try:
            val = window.localStorage.getItem(record_key())
            return int(val) if val is not None else None
        except Exception:
            return None

    def render():
        nonlocal bx,by,step,size,slot_y,slots,ctx,last_canvas_ratio
        if game is None:
            return
        # 両canvasの論理幅は600。横向きでは合計の高さを基に
        # 同じ倍率で縮小するため、盤面と候補の幅がそろう。
        step = min(580/game.cols, 650/game.rows)
        size = step/(1+game.space_ratio)
        bx = (600-step*game.cols)/2
        by = 5
        height = math.ceil(by+step*game.rows+2)
        slot_y = 18
        rack_height = slot_y+126
        if canvas.height != height:
            canvas.height = height
        if rack.height != rack_height:
            rack.height = rack_height
        ratio = 600/(height+rack_height)
        # 同じ値を描画のたびにCSSへ書かない。iPhoneでの再レイアウトを減らす。
        if ratio != last_canvas_ratio:
            el("board-stack").style.setProperty("--canvas-ratio", str(ratio))
            last_canvas_ratio = ratio

        ctx = board_ctx
        rect(0,0,600,height,"#303030")
        phase, duration, effect = animation_phase or (None, 0, None)
        elapsed = max(0, float(performance.now()) - phase_started)
        for y,row in enumerate(game.board):
            for x,p in enumerate(row):
                px,py = bx+x*step,by+y*step
                inactive = y < game.inactive_top or x >= game.cols-game.inactive_right
                rect(px,py,size,size,"#283c64" if inactive else rgb(game.cell_color))
                if game.grid_width:
                    ctx.strokeStyle = rgb(game.grid_color)
                    ctx.lineWidth = min(size/4,game.grid_width)
                    ctx.strokeRect(px,py,size,size)
                if p is not None and phase != "move":
                    block_cell(px,py,size,p)

        if phase == "move":
            # 滑らかに加速・減速しながら移動先へ描画
            t = min(1.0,elapsed/max(1,duration))
            t = t*t*(3-2*t)
            for x,y,nx,ny,color in effect:
                px = bx+(x+(nx-x)*t)*step
                py = by+(y+(ny-y)*t)*step
                block_cell(px,py,size,color)
        elif phase in ("placed","flash"):
            for x,y in effect:
                px,py = bx+x*step,by+y*step
                if phase=="flash":
                    ctx.globalAlpha = .7 if int(elapsed//120)%2==0 else .18
                    rect(px,py,size,size,"#ffffff")
                    ctx.globalAlpha = 1
                ctx.strokeStyle = "#ffeb00"
                ctx.lineWidth = min(4,size/3)
                inset = ctx.lineWidth/2
                ctx.strokeRect(px+inset,py+inset,size-2*inset,size-2*inset)

        # 選んだブロックの配置プレビュー
        if preview is not None and selected is not None:
            gx,gy = preview
            block = game.hand[selected]
            ok = game.can_place(block,gx,gy)
            ctx.globalAlpha = .62
            for x,y in occupied(block["cells"]):
                if 0<=gx+x<game.cols and 0<=gy+y<game.rows:
                    px,py = bx+(gx+x)*step,by+(gy+y)*step
                    rect(px,py,size,size,"#50ff88" if ok else "#ff4242")
                    ctx.strokeStyle = "#fff"
                    ctx.lineWidth = 2
                    ctx.strokeRect(px,py,size,size)
            ctx.globalAlpha = 1
        # 下側の候補canvasを描画
        ctx = rack_ctx
        rect(0,0,600,rack_height,"#303030")
        ctx.font = "17px sans-serif"
        ctx.fillStyle = "#fff"
        ctx.fillText("ブロック置き場", 8, slot_y+1)
        slots = []
        for i,block in enumerate(game.hand):
            x = 5+i*150
            y = slot_y+9
            rect(x,y,140,110,"#535353" if i==selected else "#414141")
            if i==selected:
                ctx.strokeStyle="#ffda50"
                ctx.lineWidth=3
                ctx.strokeRect(x+1,y+1,138,108)
            cells=block["cells"]
            s=min(28,126/len(cells[0]),94/len(cells))
            ox=x+(140-len(cells[0])*s)/2
            oy=y+(110-len(cells)*s)/2
            for cx,cy in occupied(cells):
                block_cell(ox+cx*s,oy+cy*s,s,block["color"])
            slots.append((x,y,ox,oy,s))
        ctx = board_ctx
        el("score").textContent = str(game.score)
        el("best").textContent = format_time(best)
        el("problem-name").textContent = filename.removesuffix(".json")
        busy = loading or animation is not None
        el("rotate").disabled = game.over or selected is None or not game.rotate or busy
        el("flip").disabled = game.over or selected is None or not game.flip or busy
        el("next-block").disabled = game.over or busy or pointer is not None
        for id in ("problems","conditions","replay"):
            el(id).disabled = busy
        el("guide").disabled = animation is not None

    def clock():
        now = pause_start if pause_start is not None else float(performance.now())
        return max(0, now-start) if start is not None else 0

    def tick():
        if game is None:
            return
        if game.over or animation is not None:
            return
        remaining = max(0, game.limit-math.floor(clock()/1000))
        el("time").textContent = f"{remaining//60:02d}:{remaining%60:02d}"
        el("time").style.color = "#ff5050" if remaining<=30 else "#fff"
        if remaining==0:
            game.over = True
            finish(False)

    def open_dialog(id):
        nonlocal pause_start,pointer,preview
        if animation is not None:
            return
        if pause_start is None:
            pause_start = float(performance.now())
        pointer = preview = None
        render()
        el(id).showModal()

    def close_dialog(id):
        nonlocal start,pause_start
        el(id).close()
        if pause_start is not None and start is not None:
            start += float(performance.now())-pause_start
        pause_start = None

    def finish(clear):
        nonlocal best,selected,pointer,preview
        selected=pointer=preview=None
        if clear:
            elapsed = max(1,int(clock()))
            new_best = best is None or elapsed<best
            detail = f"所要時間：{format_time(elapsed)}"
            if new_best:
                try:
                    window.localStorage.setItem(record_key(),str(elapsed))
                    best = elapsed
                    detail += "　自己ベスト更新！"
                except Exception:
                    detail += "　記録を保存できませんでした。"
            el("result-title").textContent = "クリア！"
            el("result-text").textContent = detail
            message("全ブロック消去！")
        else:
            el("result-title").textContent = "タイムアップ！"
            el("result-text").textContent = "もう一度挑戦してください。"
            message("制限時間終了")
        render()
        open_dialog("result-dialog")

    def complete_placement(result):
        """演出終了（またはライン未完成）の結果を表示する。"""
        if result is not None:
            count,chains=result
            if count:
                message(f"{chains}連鎖！ {count}ピース消去！" if chains>=2 else f"{count}ピース消去！")
            else:
                message("ブロックを配置しました")
        if game.clear:
            finish(True)
        else:
            tick()
            render()

    def phase_message():
        nonlocal animation_chain
        if animation_phase[0] == "flash":
            animation_chain += 1
            message("ライン完成！" if animation_chain == 1 else f"{animation_chain}連鎖！")

    def animate_frame(timestamp):
        """ブラウザの再描画周期で次の段階へ進む（入力をブロックしない）。"""
        nonlocal animation,animation_phase,phase_started,start,pause_start
        if animation is None:
            return

        now = float(performance.now())
        if now-phase_started >= animation_phase[1]:
            try:
                animation_phase = next(animation)
                phase_started = float(performance.now())
                phase_message()
            except StopIteration as result:
                # 演出時間を制限時間・自己ベストから除外
                if start is not None and pause_start is not None:
                    start += float(performance.now())-pause_start
                pause_start = None
                animation = animation_phase = None
                complete_placement(result.value)
                return

        render()
        window.requestAnimationFrame(animation_proxy)

    animation_proxy = create_proxy(animate_frame)
    proxies.append(animation_proxy)

    def begin_placement(index,gx,gy):
        nonlocal start,pause_start,animation,animation_phase,phase_started,animation_chain
        if animation is not None or loading or game.over:
            return
        now = float(performance.now())
        if start is None:
            start = now
        # ラインが完成しないときは即座に処理が終了する
        steps = game.place_steps(index,gx,gy)
        try:
            first = next(steps)
        except StopIteration as result:
            complete_placement(result.value)
            return

        # 配置直後から描画・入力制御を開始し、時計を一時停止
        pause_start = now
        animation = steps
        animation_phase = first
        phase_started = float(performance.now())
        animation_chain = 0
        message("ブロックを配置しました")
        phase_message()
        render()
        window.requestAnimationFrame(animation_proxy)

    def reset(new_data, name, conditions=None):
        nonlocal game,data,filename,start,pause_start,best,selected,pointer,preview
        new_game=Game(new_data,library,conditions)
        game,data,filename=new_game,new_data,name
        start=pause_start=selected=pointer=preview=None
        best=read_best()
        tick()
        render()
        message("候補をドラッグ、または選択して盤面をタップ")

    async def load_json(path):
        response=await fetch(path)
        if not response.ok:
            raise ValueError(f"{path} を読み込めません (HTTP {response.status})")
        return json.loads(str(await response.text()))

    async def load_problem(name):
        nonlocal loading
        if animation is not None:
            return
        loading=True
        render()
        el("problem-ok").disabled=True
        el("problem-cancel").disabled=True
        try:
            if name not in maps:
                raise ValueError("問題を選択してください")
            info=await load_json("maps/"+quote(name,safe=""))
            reset(info,name)
            if el("problem-dialog").open:
                close_dialog("problem-dialog")
        except Exception as err:
            message(f"問題読込エラー：{err}")
        finally:
            loading=False
            render()
            el("problem-ok").disabled=False
            el("problem-cancel").disabled=False

    async def initialize():
        nonlocal library,maps
        try:
            library=await load_json("blocks/block.json")
            maps=await load_json("map_list.json")
            if not isinstance(maps,list) or not maps:
                raise ValueError("map_list.json に問題がありません")
            for name in maps:
                option=document.createElement("option")
                option.value=name
                option.textContent=name.removesuffix(".json")
                el("problem-list").appendChild(option)
            el("problem-list").selectedIndex=0
            await load_problem(maps[0])
        except Exception as err:
            message(f"読み込みエラー：{err}")

    def xy(e):
        """現在のポインター位置を、重なっているcanvasの論理座標に変換。
        候補canvasでつかんだ後も盤面上の座標を正しく取得する。"""
        # iPhone専用処理ではJavaScript側で座標変換済み。
        logical = getattr(e,"logical",None)
        if logical is not None:
            return logical
        for area,surface in (("board",canvas),("rack",rack)):
            r=surface.getBoundingClientRect()
            if (r.width > 0 and r.height > 0
                    and r.left <= e.clientX < r.left+r.width
                    and r.top <= e.clientY < r.top+r.height):
                return (area,
                        (e.clientX-r.left)*surface.width/r.width,
                        (e.clientY-r.top)*surface.height/r.height)
        return None,-1,-1

    def cell_at(x,y):
        gx,gy=math.floor((x-bx)/step),math.floor((y-by)/step)
        if 0<=gx<game.cols and 0<=gy<game.rows:
            return gx,gy
        return None

    def pick(x,y):
        for i,(sx,sy,ox,oy,s) in enumerate(slots):
            if sx<=x<sx+140 and sy<=y<sy+110:
                cells=occupied(game.hand[i]["cells"])
                a=(math.floor((x-ox)/s),math.floor((y-oy)/s))
                return i,a if a in cells else cells[0]
        return None

    def down(e):
        nonlocal selected,anchor,pointer,preview
        if game is None or game.over or loading or animation is not None or pointer is not None:
            return
        # マウスの左ボタンだけを限定する。タッチのbutton値には依存しない。
        if getattr(e,"pointerType","mouse") == "mouse" and e.button != 0:
            return
        e.preventDefault()
        area,x,y=xy(e)
        hit=pick(x,y) if area == "rack" else None
        if hit:
            selected,anchor=hit
            pointer=(e.pointerId,x,y,True)
            message(f"候補 {selected+1} を選択しました")
        elif area == "board" and selected is not None and cell_at(x,y) is not None:
            pointer=(e.pointerId,x,y,False)
            gx,gy=cell_at(x,y)
            preview=(gx-anchor[0],gy-anchor[1])
        else:
            return
        # 操作を開始したcanvasでドラッグを捕捉し、ボタンの上を
        # 通って盤面へ移動してもpointerupを受信できるようにする。
        surface = rack if area == "rack" else canvas
        # TouchEventにはpointerIdのキャプチャ機能がないため不要。
        # PointerEventのキャプチャが失敗してもwindow側で追跡を続ける。
        if not getattr(e,"native_touch",False):
            try:
                surface.setPointerCapture(e.pointerId)
            except Exception:
                pass
        render()

    def move(e):
        nonlocal preview
        if pointer is None or pointer[0]!=e.pointerId:
            return
        e.preventDefault()
        area,x,y=xy(e)
        cell=cell_at(x,y) if area == "board" else None
        preview=(cell[0]-anchor[0],cell[1]-anchor[1]) if cell else None
        render()

    def up(e):
        nonlocal pointer,preview,selected
        if pointer is None or pointer[0]!=e.pointerId:
            return
        e.preventDefault()
        area,x,y=xy(e)
        cell=cell_at(x,y) if area == "board" else None
        pointer=preview=None
        if (cell is not None and selected is not None
                and not game.over and not loading and animation is None):
            gx,gy=cell[0]-anchor[0],cell[1]-anchor[1]
            if game.can_place(game.hand[selected],gx,gy):
                index=selected
                selected=None
                begin_placement(index,gx,gy)
                # begin_placement内で描画済み。二度描画しない。
                return
            else:
                message("ここには配置できません")
        elif selected is not None:
            message(f"候補 {selected+1} を選択しました。盤面をタップしてください")
        render()

    def cancel(e):
        nonlocal pointer,preview
        if pointer is not None and pointer[0]==e.pointerId:
            pointer=preview=None
            render()

    # =========================
    # スマホのタッチ専用イベント
    # =========================
    def release_input(e=None):
        """タッチキャンセル・画面回転などで入力が残らないようにする。"""
        nonlocal pointer,preview
        if pointer is not None or preview is not None:
            pointer=preview=None
            render()

    def visibility_changed(e):
        if document.hidden:
            release_input()

    def accept_pointer(e):
        # 同じタッチをPointerEventとTouchEventで二重処理しない。
        return not ((native_touch or iphone_input)
                    and getattr(e,"pointerType","mouse") == "touch")

    def pointer_down(e):
        if accept_pointer(e):
            down(e)

    def pointer_move(e):
        if accept_pointer(e):
            move(e)

    def pointer_up(e):
        if accept_pointer(e):
            up(e)

    def pointer_cancel(e):
        if accept_pointer(e):
            cancel(e)

    def touch_as_pointer(touch):
        # 共通の配置・プレビュー処理をそのまま利用する。
        # タッチ識別子はマウスのpointerIdとは別形式にする。
        return SimpleNamespace(
            pointerId=("touch", int(touch.identifier)),
            clientX=touch.clientX, clientY=touch.clientY,
            pointerType="touch", button=0, native_touch=True,
            preventDefault=lambda: None
        )

    def touch_start(e):
        if not native_touch:
            return
        if e.cancelable:
            e.preventDefault()
        # 前回のタッチ終了を受信できなかった場合も次の１本指で復帰。
        if int(e.touches.length) == 1 and pointer is not None:
            release_input()
        if pointer is None and e.changedTouches.length:
            down(touch_as_pointer(e.changedTouches.item(0)))

    def route_touch(e, callback):
        if not native_touch or pointer is None:
            return
        if e.cancelable:
            e.preventDefault()
        for i in range(int(e.changedTouches.length)):
            ev = touch_as_pointer(e.changedTouches.item(i))
            if pointer is not None and ev.pointerId == pointer[0]:
                callback(ev)
                break

    def touch_move(e):
        route_touch(e, move)

    def touch_end(e):
        route_touch(e, up)

    def touch_cancel(e):
        route_touch(e, cancel)

    # =========================
    # iPhone：JavaScriptで全画面のタッチを受信する専用処理
    # =========================
    def iphone_gesture(action, ident, area, x, y):
        nonlocal selected,anchor,pointer,preview
        action,area = str(action),str(area)
        if action == "cancel":
            release_input()
            return

        if game is None or game.over or loading or animation is not None:
            release_input()
            return

        ev = SimpleNamespace(
            pointerId=("iphone",int(ident)),
            logical=(area,float(x),float(y)),
            clientX=0,clientY=0,pointerType="touch",button=0,
            native_touch=True,preventDefault=lambda:None
        )

        if action == "start":
            # 毎回独立したタッチとして開始。前回の入力を必ず解除。
            release_input()
            down(ev)
        elif action == "move":
            move(ev)
        elif action == "end":
            try:
                if pointer is not None and pointer[0] == ev.pointerId:
                    up(ev)
                elif area == "rack":
                    # Safariでpointer状態だけ失われた場合でも、
                    # 候補のタップは座標から直接選択する。
                    hit=pick(float(x),float(y))
                    if hit:
                        selected,anchor=hit
                        message(f"候補 {selected+1} を選択しました。盤面をタップしてください")
                        render()
            finally:
                release_input()
        elif action == "rack-click" and area == "rack":
            # Safariの互換clickだけ届いた場合にも、候補を選べる。
            release_input()
            hit=pick(float(x),float(y))
            if hit:
                selected,anchor=hit
                message(f"候補 {selected+1} を選択しました。盤面をタップしてください")
                render()

    # iPhoneだけ専用ブリッジを使う。正常なPC・タブレットは従来方式。
    try:
        agent=str(window.navigator.userAgent)
        if "iPhone" in agent or "iPod" in agent:
            proxy=create_proxy(iphone_gesture)
            proxies.append(proxy)
            iphone_input=bool(window.lineRemoveInstallIPhoneInput(proxy))
    except Exception:
        iphone_input=False

    def transform(rotate):
        nonlocal anchor
        if (game is not None and not game.over and not loading
                and animation is None and selected is not None
                and game.transform(selected,rotate)):
            anchor=occupied(game.hand[selected]["cells"])[0]
            render()

    def next_blocks(e):
        nonlocal selected,preview
        if game and not game.over and not loading and animation is None and pointer is None:
            game.fill_hand()
            selected=preview=None
            message("次のブロック候補を表示しました")
            render()

    def replay(e=None):
        if game is None or loading or animation is not None:
            return
        if el("result-dialog").open:
            close_dialog("result-dialog")
        reset(data,filename,(game.rotate,game.flip,game.limit))

    def conditions(e):
        if game is None or loading or animation is not None:
            return
        el("rotate-setting").checked=game.rotate
        el("flip-setting").checked=game.flip
        el("limit-setting").value=str(game.limit)
        open_dialog("condition-dialog")

    def apply_conditions(e):
        if game is None or loading or animation is not None:
            return
        try:
            limit=int(str(el("limit-setting").value))
            if limit<30:
                raise ValueError()
        except ValueError:
            window.alert("制限時間は30秒以上の整数を入力してください")
            return
        chosen=(bool(el("rotate-setting").checked),bool(el("flip-setting").checked),limit)
        close_dialog("condition-dialog")
        reset(data,filename,chosen)

    # 盤面・候補の両方でタップとドラッグを受け付ける
    for surface in (canvas,rack):
        bind(surface,"pointerdown",pointer_down)
        bind(surface,"lostpointercapture",pointer_cancel)
        bind(surface,"contextmenu",lambda e:e.preventDefault())
        if native_touch and not iphone_input:
            # スクロールや互換マウスイベントを発生させず直接処理する。
            bind(surface,"touchstart",touch_start,nonpassive=True)
            bind(surface,"touchmove",touch_move,nonpassive=True)
            bind(surface,"touchend",touch_end,nonpassive=True)
            bind(surface,"touchcancel",touch_cancel,nonpassive=True)

    # PointerEventの終了はwindowで受け取る。canvas外で指・マウスを
    # 離した場合も入力が残らないようにする。
    bind(window,"pointermove",pointer_move)
    bind(window,"pointerup",pointer_up)
    bind(window,"pointercancel",pointer_cancel)
    bind(window,"blur",release_input)
    bind(window,"orientationchange",release_input)
    bind(document,"visibilitychange",visibility_changed)
    bind(el("rotate"),"click",lambda e:transform(True))
    bind(el("flip"),"click",lambda e:transform(False))
    bind(el("next-block"),"click",next_blocks)
    bind(el("replay"),"click",replay)
    bind(el("result-replay"),"click",replay)
    bind(el("problems"),"click",lambda e:open_dialog("problem-dialog"))
    bind(el("problem-ok"),"click",lambda e:asyncio.ensure_future(load_problem(str(el("problem-list").value))))
    bind(el("conditions"),"click",conditions)
    bind(el("condition-ok"),"click",apply_conditions)
    bind(el("guide"),"click",lambda e:open_dialog("guide-dialog"))
    for button,dlg in [("problem-cancel","problem-dialog"),("condition-cancel","condition-dialog"),
                       ("guide-close","guide-dialog"),("result-close","result-dialog")]:
        bind(el(button),"click",lambda e,d=dlg:close_dialog(d))
    # ESCでもタイマーを正しく再開する。
    for dlg in ("problem-dialog","condition-dialog","guide-dialog","result-dialog"):
        def escape(e,d=dlg):
            e.preventDefault()
            if not loading:
                close_dialog(d)
        bind(el(dlg),"cancel",escape)
    timer=create_proxy(tick)
    proxies.append(timer)
    window.setInterval(timer,200)
    asyncio.ensure_future(initialize())


if __name__ == "__main__" or __import__("sys").platform == "emscripten":
    browser_main()
