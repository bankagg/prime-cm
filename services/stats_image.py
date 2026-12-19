"""Purple PRIME PNG statistics cards."""
from pathlib import Path
try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # Pillow is optional: the bot must still start without it.
    Image = ImageDraw = ImageFont = None


PURPLE = (151, 92, 255)
BG = (15, 10, 28)
PANEL = (35, 24, 58)
WHITE = (247, 241, 255)
MUTED = (190, 171, 218)

def _font(size, bold=False):
    candidates = ["C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
                  "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    for path in candidates:
        try: return ImageFont.truetype(path, size)
        except OSError: pass
    return ImageFont.load_default()

def _rounded(draw, xy, radius, fill, outline=None, width=1):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)

def global_card(stats, output):
    if Image is None:
        return None
    im = Image.new("RGB", (1200, 760), BG); d = ImageDraw.Draw(im)
    d.rounded_rectangle((24,24,1176,736), radius=34, fill=(23,15,41), outline=(91,55,142), width=3)
    d.text((70,58), "PRIME", font=_font(58, True), fill=WHITE)
    d.text((72,125), "MANAGER GRAND  /  GLOBAL STATISTICS", font=_font(22, True), fill=PURPLE)
    d.line((70,175,1130,175), fill=(83,58,116), width=2)
    cards=[("ПОЛЬЗОВАТЕЛИ",stats["users"]),("БЕСЕДЫ",stats["chats"]),("СООБЩЕНИЯ",stats["messages"]),("СОТРУДНИКИ",stats["staff"]),("VIP",stats["vip"]),("ВСЕГО ТИКЕТОВ",stats["reports"]),("ОЖИДАЮТ",stats["open"]),("В РАБОТЕ",stats["progress"]),("ЗАКРЫТО",stats["closed"])]
    for i,(label,value) in enumerate(cards):
        col=i%3; row=i//3; x=70+col*355; y=210+row*155
        _rounded(d,(x,y,x+325,y+125),22,PANEL,(76,48,111),2)
        d.text((x+22,y+18),label,font=_font(17,True),fill=MUTED)
        d.text((x+22,y+53),f"{value:,}".replace(","," "),font=_font(39,True),fill=WHITE)
    d.text((70,690),"PRIME MANAGER  •  LIVE DATABASE SNAPSHOT",font=_font(16,True),fill=(150,125,183))
    Path(output).parent.mkdir(parents=True,exist_ok=True); im.save(output,"PNG",optimize=True); return str(output)

def staff_card(username, role, status, stats, output):
    if Image is None:
        return None
    im=Image.new("RGB",(1000,620),BG); d=ImageDraw.Draw(im)
    d.rounded_rectangle((24,24,976,596),radius=32,fill=(23,15,41),outline=(91,55,142),width=3)
    d.text((65,55),"PRIME",font=_font(52,True),fill=WHITE)
    d.text((67,115),"STAFF PERFORMANCE",font=_font(20,True),fill=PURPLE)
    d.text((65,180),username,font=_font(34,True),fill=WHITE)
    d.text((65,232),f"{role}  •  {status}",font=_font(20),fill=MUTED)
    values=[("ПРИНЯТО",stats["taken"]),("ЗАКРЫТО",stats["closed"]),("ОТВЕТОВ",stats["replies"]),("НАЗНАЧЕНО",stats["assigned"])]
    for i,(label,value) in enumerate(values):
        x=65+(i%2)*445; y=310+(i//2)*125
        _rounded(d,(x,y,x+405,y+95),18,PANEL,(76,48,111),2)
        d.text((x+20,y+13),label,font=_font(16,True),fill=MUTED)
        d.text((x+20,y+42),str(value),font=_font(30,True),fill=WHITE)
    d.text((65,555),"PRIME MANAGER GRAND",font=_font(15,True),fill=(150,125,183))
    Path(output).parent.mkdir(parents=True,exist_ok=True); im.save(output,"PNG",optimize=True); return str(output)
