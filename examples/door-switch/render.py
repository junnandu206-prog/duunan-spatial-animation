"""Render a deterministic 2.5D miniature with stdlib Python + FFmpeg."""
from array import array
import argparse
import math
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parents[1] / ".agents" / "skills" / "duunan-spatial-animation"
sys.path.insert(0, str(SKILL / "scripts"))
from check_plan import load_plan  # noqa: E402


def blend(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def ease(lo, hi, frame):
    t = min(1.0, max(0.0, (frame - lo) / (hi - lo)))
    return t * t * (3 - 2 * t)


class Canvas:
    def __init__(self, width, height, color):
        self.w, self.h = width, height
        self.data = bytearray(bytes(color) * (width * height))

    def row(self, y, left, right, color):
        a, b = max(0, math.ceil(left)), min(self.w, math.ceil(right))
        if 0 <= y < self.h and b > a:
            i = 3 * (y * self.w + a)
            self.data[i:i + 3 * (b - a)] = bytes(color) * (b - a)

    def poly(self, points, color):
        y0 = max(0, math.floor(min(y for _, y in points)))
        y1 = min(self.h, math.ceil(max(y for _, y in points)))
        edges = list(zip(points, points[1:] + points[:1]))
        for y in range(y0, y1):
            yy = y + 0.5
            xs = sorted(x0 + (yy - a) * (x1 - x0) / (b - a)
                        for (x0, a), (x1, b) in edges
                        if min(a, b) <= yy < max(a, b))
            for left, right in zip(xs[::2], xs[1::2]):
                self.row(y, left, right, color)

    def ellipse(self, x, y, rx, ry, color):
        for yi in range(max(0, math.ceil(y - ry)), min(self.h, math.ceil(y + ry))):
            h = ((yi + 0.5 - y) / ry) ** 2
            if h < 1:
                dx = rx * math.sqrt(1 - h)
                self.row(yi, x - dx, x + dx, color)

    def line(self, a, b, width, color):
        dx, dy = b[0] - a[0], b[1] - a[1]
        r = width / 2
        d = math.hypot(dx, dy)
        if d > 0:
            ox, oy = -dy * r / d, dx * r / d
            self.poly([(a[0]+ox,a[1]+oy), (b[0]+ox,b[1]+oy),
                       (b[0]-ox,b[1]-oy), (a[0]-ox,a[1]-oy)], color)
        for x, y in (a, b):
            self.ellipse(x, y, r, r, color)

    def ppm(self):
        return f"P6\n{self.w} {self.h}\n255\n".encode("ascii") + self.data


# An original, limited-colour paper-cut set. World axes: x right, y up, z away.
INK = (13, 20, 30)
WALL_Z = 6.2
DOOR_X = 1.06
SWITCH = (.38, 1.31, 3.65)


def shade(a, b, t):
    return tuple(round(v) for v in blend(a, b, min(1, max(0, t))))


def state_at(frame, plan):
    shot = next(s for s in plan["shots"] if s["start"] <= frame < s["end"])
    cues = {b["name"]: b["frame"] for s in plan["shots"] for b in s["beats"]}
    dip = ease(cues["contact"], cues["press"], frame)
    dip *= 1 - ease(cues["press"]+2, cues["release"], frame)
    button = (SWITCH[0], SWITCH[1], SWITCH[2] + .100*dip)
    hold = ease(cues["reach"], cues["contact"], frame) * (1-ease(cues["release"], cues["release"]+8, frame))
    light = 0 if frame < cues["reveal"] else .04 + .96*ease(cues["reveal"], cues["reveal"]+18, frame)
    return shot, cues, button, hold, light


class Scene:
    def __init__(self, canvas, cam):
        self.c = canvas
        self.x, self.y, self.z, focal, self.yaw, self.anchor = cam
        self.focal = focal * canvas.w / 432

    def p(self, point):
        x, y, z = point
        dx, dz = x - self.x, z - self.z
        cx = dx * math.cos(self.yaw) - dz * math.sin(self.yaw)
        depth = max(.22, dz * math.cos(self.yaw) + dx * math.sin(self.yaw))
        return self.c.w*.5 + cx*self.focal/depth, self.c.h*self.anchor + (self.y-y)*self.focal/depth

    def surface(self, points, color):
        self.c.poly([self.p(v) for v in points], color)

    def line(self, a, b, width, color):
        self.c.line(self.p(a), self.p(b), max(.7, width*self.c.w/432), color)

    def wall(self, x1, x2, y1, y2, z, color):
        self.surface([(x1,y1,z),(x2,y1,z),(x2,y2,z),(x1,y2,z)], color)

    def floor(self, x1, x2, z1, z2, color):
        self.surface([(x1,0,z1),(x2,0,z1),(x2,0,z2),(x1,0,z2)], color)


def camera_at(kind, frame):
    if kind == "entry":
        return (-.80+.20*ease(0,53,frame), 1.59, -.08, 465, .02, .43)
    if kind == "contact":
        t = ease(54,101,frame)
        return (-.22+.11*t, 1.26, .68+.13*t, 560, -.045, .45)
    if kind == "wait":
        t = ease(102,131,frame)
        return (-.48, 1.94+.28*t, .28+.14*t, 483, -.10, .45)
    t = ease(132,211,frame)
    return (.05+.31*t, 1.40-.12*t, .33+.25*t, 482, -.12, .43)


def draw_set(s, frame, light):
    c,z = s.c, WALL_Z
    s.surface([(-3.3,0,1.45),(-3.3,0,z),(-3.3,4,z),(-3.3,4,1.45)], (18,33,46))
    s.surface([(3.3,0,z),(3.3,0,1.45),(3.3,4,1.45),(3.3,4,z)], (11,22,33))
    for j in range(24):
        y = j*.17
        color = shade((36,52,61),(13,24,37),j/24)
        s.wall(-3.31,3.31,y-.008,y+.172,z,color)
    for j in range(-9,10):
        x=j*.39
        s.wall(x,x+.010,.66,3.26,z-.003,(42,60,66))
        s.wall(x+.015,x+.029,.66,3.26,z-.003,(24,41,52))

    # The window moon motif gives a blue key instead of illuminating the scene.
    s.wall(-2.91,-1.56,1.57,3.00,z-.014,INK)
    s.wall(-2.84,-1.63,1.64,2.93,z-.02,(43,73,92))
    s.wall(-2.80,-1.67,1.69,2.88,z-.025,(25,52,75))
    moon = s.p((-2.43,2.56,z-.032))
    mr = s.focal/(z-s.z)*.128
    c.ellipse(*moon,mr*1.40,mr*1.40,(43,69,89))
    c.ellipse(*moon,mr,mr,(168,200,198))
    s.line((-2.25,1.65,z-.036),(-2.25,2.91,z-.036),5,(19,34,47))
    s.line((-2.85,2.11,z-.036),(-1.63,2.11,z-.036),5,(19,34,47))
    s.wall(-3.3,3.3,.06,.64,z-.015,(25,40,47))
    for j in range(-7,8):
        x=j*.46
        s.wall(x,x+.015,.14,.61,z-.018,(36,51,55))
    s.wall(-3.3,3.3,.585,.665,z-.020,(52,66,66))
    s.wall(-3.3,3.3,.04,.095,z-.025,(16,28,39))
    s.wall(-3.3,3.3,3.18,3.24,z-.020,(8,17,28))
    s.wall(-3.3,3.3,3.24,3.264,z-.020,(54,73,79))

    # Floorboard gaps converge to the back wall. Moonlight remains cool.
    s.floor(-3.32,3.32,1.45,z,(37,48,57))
    for j in range(-12,12):
        x1,x2 = .29*j,.29*(j+1)
        co = shade((27,39,48),(64,67,66),((j*5)%13)/18)
        s.floor(x1+.008,x2-.004,1.45,z,co)
        for q in range(3):
            zz=2.1+q*1.2+(j%3)*.24
            s.line((x1,0,zz),(x2,0,zz),1.15,(24,33,43))
    s.surface([(-2.86,0,z-.02),(-1.66,0,z-.02),(-1.30,0,3.36),(-3.15,0,3.36)],(45,65,75))
    s.line((-2.29,0,z-.054),(-2.22,0,3.37),2.5,(34,51,67))
    s.line((-3.2,0,3.12),(-1.25,0,3.12),2,(27,39,49))

    x=DOOR_X
    s.wall(x-.89,x+.89,0,2.88,z-.025,(10,18,29))
    s.wall(x-.82,x+.82,0,2.81,z-.035,(74,65,63))
    s.wall(x-.746,x+.746,.046,2.72,z-.042,(38,34,39))
    s.wall(x-.71,x+.71,.06,2.68,z-.061,(66,48,50))
    for y1,y2 in ((.29,1.05),(1.17,2.42)):
        s.wall(x-.57,x+.57,y1,y2,z-.066,(41,34,43))
        s.wall(x-.53,x+.53,y1+.045,y2-.039,z-.07,(83,57,54))
        s.line((x-.53,y1+.045,z-.073),(x-.53,y2-.039,z-.073),2.4,(105,77,66))
    s.wall(x+.43,x+.55,1.13,1.47,z-.077,(48,41,42))
    gx,gy=s.p((x+.49,1.29,z-.08))
    c.ellipse(gx,gy,6,6,(118,82,49))
    c.ellipse(gx-1,gy-1,4,4,(191,144,88))
    s.line((x-.78,.06,z-.085),(x-.78,2.77,z-.085),2.2,(121,104,86))
    s.line((x-.67,.054,z-.090),(x+.67,.054,z-.090),3,(10,17,23))

    if light > 0:
        # A low amber wedge is anchored to the actual closed door threshold.
        end=5.65-2.45*light
        base=z-.103
        for i in range(20,0,-1):
            f=i/20
            v=(1-f)*.47
            l=.60+f*.33
            s.surface([(x-l,0,base),(x+l,0,base),
                      (x+l+.24,0,end+v),(x-l-.5,0,end+v)],
                      shade((43,49,52),(198,122,56),light*(1.045-f*.78)))
        s.surface([(x-.58,0,base),(x+.58,0,base),(x+.61,0,5.52),(x-.70,0,5.52)],
                  shade((56,59,53),(250,189,100),light))
        s.line((x-.67,.055,z-.10),(x+.67,.055,z-.10),5.5,shade((40,41,49),(255,199,114),light))
        s.line((x-.66,.054,z-.11),(x+.66,.054,z-.11),2.2,shade((98,73,58),(255,242,198),light))

    # Set detail: a hanging lamp stays unlit before and after the switch.
    lamp = (-.55, 3.06, 4.00)
    lx, ly=s.p(lamp)
    ls=s.focal/(lamp[2]-s.z)
    s.line((lamp[0],3.8,lamp[2]),lamp,2.1,(8,17,27))
    c.poly([(lx-ls*.39,ly+ls*.28),(lx-ls*.21,ly),(lx+ls*.21,ly),(lx+ls*.39,ly+ls*.28)],(30,47,56))
    c.ellipse(lx,ly+ls*.28,ls*.39,ls*.075,(8,18,28))
    c.ellipse(lx,ly+ls*.29,ls*.081,ls*.043,(95,107,104))
    c.line((lx-ls*.20,ly+1),(lx+ls*.19,ly+1),max(1,ls*.014),(92,115,118))
    # Tiny dust motes use frame-relative coordinates and no RNG.
    for i in range(18):
        x0=-2.35+(i*17%41)*.104
        y0=.6+(i*7%23)*.117
        z0=3.76+(i*11%16)*.114
        xx,yy=s.p((x0+.033*math.sin(frame*.039+i),y0-.075*math.sin(frame*.012+i),z0))
        c.ellipse(xx,yy,1+(i%3)*.22,1+(i%3)*.22,(66,86,91))


def draw_switch(s, button, on):
    c = s.c
    x,y,z = SWITCH
    p, q = s.p((x,0,z+.16)), s.p((x,y,z+.16))
    k=s.focal/(z-s.z)
    c.ellipse(*p,.30*k,.07*k,(19,27,35))
    c.ellipse(p[0],p[1]-1,.16*k,.055*k,(55,58,58))
    c.line(p,q,.089*k,(17,25,33))
    c.line((p[0]-k*.014,p[1]-4),(q[0]-k*.014,q[1]),.025*k,(139,117,77))
    s.wall(x-.19,x+.19,y-.285,y+.23,z+.114,INK)
    s.wall(x-.163,x+.163,y-.248,y+.199,z+.11,(160,126,79))
    s.wall(x-.129,x+.129,y-.205,y+.164,z+.105,(71,66,59))
    for dx in (-.12,.12):
        c.ellipse(*s.p((x+dx,y+.163,z+.092)),1.6,1.6,INK)
    hx,hy=s.p(button)
    c.ellipse(hx,hy,k*.112,k*.112,INK)
    c.ellipse(hx,hy,k*.085,k*.085,(145,90,53))
    c.ellipse(hx-1,hy-1,k*.059,k*.059,(188,123,72))
    ix,iy=s.p((x,y+.150,z+.088))
    if on:
        c.ellipse(ix,iy,k*.034,k*.034,(109,84,33))
    c.ellipse(ix,iy,k*.018,k*.018,(255,218,132) if on else (49,45,44))


def draw_character(s, frame, ticks, button, hold, light):
    c = s.c
    walk=ease(0,ticks["stop"],frame)
    step=ease(ticks["reaction"],ticks["backstep"]+9,frame)
    x=-1.31+.57*walk-.15*step
    z=4.70-1.13*walk-.11*step
    cycle=(frame-3)*math.pi/13
    stride=(1-ease(37,47,frame))*math.sin(cycle)
    bob=abs(stride)*.058
    curiosity=ease(ticks["backstep"]+10,ticks["backstep"]+33,frame)
    lean=.09*hold-.066*step+.082*curiosity
    k=s.focal/(z-s.z)
    key=shade((183,211,203),(255,226,180),light*.72)
    skin=shade((232,217,183),(255,223,168),light*.76)
    shadow=(30,36,41)
    bottom=s.p((x,0,z))
    for j in (1,.76,.52):
        c.ellipse(*bottom,k*.31*j,k*.078*j,shade((42,51,56),shadow,1-j*.68))
    hip=(x,.70+bob,z)
    shoulders=(x+lean,1.29+bob,z)
    head=(x+lean+.012,1.72+bob,z-.018)
    for sign in (-1,1):
        fd=math.sin(cycle+sign*math.pi/2)*(1-ease(40,47,frame))
        ankle=(x+sign*.124,.053+max(0,fd)*.094,z+.21*fd)
        knee=(x+sign*.129,.39+.03*fd,z+.08*fd)
        outer=p_leg(s,(x+sign*.11,hip[1],z),knee,ankle,k)
        c.line((outer[0]-k*.04,outer[1]),(outer[0]+k*.095,outer[1]),k*.099,INK)
        c.line((outer[0]-k*.015,outer[1]-1),(outer[0]+k*.073,outer[1]-1),k*.043,(69,81,84))

    sx,sy=s.p(shoulders)
    hx,hy=s.p(hip)
    c.poly([(sx-k*.24,sy),(sx+k*.22,sy),(hx+k*.28,hy+.05*k),
            (hx+k*.18,hy+.09*k),(hx-k*.23,hy+.077*k),(hx-k*.28,hy+.017*k)],INK)
    c.poly([(sx-k*.195,sy+k*.02),(sx+k*.18,sy+k*.018),(hx+k*.233,hy+.017*k),
            (hx-k*.229,hy+.039*k)],shade((49,113,119),(99,133,108),light*.55))
    c.line((sx-k*.15,sy+k*.038),(hx-k*.185,hy),k*.024,(99,156,151))
    c.line((sx+k*.023,sy+k*.075),(hx+k*.059,hy+.014*k),k*.018,(26,67,83))
    for i in range(3):
        c.ellipse(sx+.048*k,sy+(.20+i*.103)*k,.015*k,.015*k,(163,144,98))
    c.line((sx-k*.115,sy+k*.136),(sx+k*.029,sy+k*.160),k*.089,INK)
    c.line((sx-k*.115,sy+k*.131),(sx+k*.029,sy+k*.149),k*.062,key)
    # The orange scarf makes the actor readable against the cool set.
    c.line((sx-k*.12,sy-k*.020),(sx+k*.17,sy+k*.058),k*.109,INK)
    c.line((sx-k*.10,sy-k*.021),(sx+k*.16,sy+k*.049),k*.072,(206,118,65))
    c.line((sx-k*.074,sy+k*.026),(sx-k*.141,sy+k*.202),k*.051,(160,87,58))

    elbow=(x-.265,1.04+bob,z+.04)
    off=(x-.26,.83+bob,z-.13*stride)
    draw_arm(s,(x-.175,1.23+bob,z),elbow,off,k,skin,back=True)
    rest=(x+.28,.84+bob,z+.11*stride)
    palm=blend(rest,button,hold)
    elbow=blend((x+.255,1.036,z-.04), (x+.61,1.29,z-.025), hold)
    draw_arm(s,(x+.175+lean,1.23+bob,z-.015),elbow,palm,k,skin)

    qx,qy=s.p(head)
    up=ease(ticks["look-up"],ticks["look-up"]+8,frame)*(1-ease(ticks["relay"],ticks["reveal"]+4,frame))
    startled=ease(ticks["reaction"]-3,ticks["reaction"]+8,frame)*(1-.87*curiosity)
    c.ellipse(qx,qy,k*.291,k*.317,INK)
    c.ellipse(qx+k*.023,qy+k*.022,k*.254,k*.27,skin)
    c.ellipse(qx-k*.223,qy+k*.055,k*.067,k*.084,INK)
    c.ellipse(qx-k*.222,qy+k*.054,k*.044,k*.05,skin)
    # Original flat cap and bent brim rather than a generic geometry head.
    c.poly([(qx+dx*k,qy+dy*k) for dx,dy in
            [(-.285,-.08),(-.29,-.198),(-.17,-.321),(.11,-.341),(.29,-.205),
             (.32,-.115),(.40,-.081),(.28,-.018),(.14,-.068),(-.1,-.101)]],INK)
    c.poly([(qx+dx*k,qy+dy*k) for dx,dy in
            [(-.252,-.119),(-.267,-.188),(-.15,-.303),(.10,-.319),
             (.26,-.191),(.27,-.12),(.13,-.097),(-.09,-.118)]],(79,110,117))
    c.line((qx-k*.083,qy-k*.279),(qx+k*.102,qy-k*.286),.014*k,(149,174,166))
    c.line((qx+k*.008,qy-k*.11),(qx+k*.315,qy-k*.065),.021*k,(42,71,82))
    wink=abs(frame-39)<2 or abs(frame-117)<2 or abs(frame-199)<2
    for ox in (-.060,.111):
        xx=qx+k*(ox+.018+hold*.032-startled*.010+curiosity*.024)
        yy=qy+k*(.018-up*.102)
        c.line((xx-k*.044,yy-k*.056-startled*k*.024),(xx+k*.022,yy-k*.066-startled*k*.024),.018*k,INK)
        c.ellipse(xx,yy,.018*k,max(1,.023*k*(.12 if wink else 1)),INK)
    c.line((qx+k*.103,qy+k*.063),(qx+k*.134,qy+k*.082),.014*k,(132,99,75))
    c.ellipse(qx+k*.049,qy+k*.154,k*(.047-.018*startled),k*(.012+.060*startled),INK)
    if light > .25:
        c.line((qx+k*.19,qy+k*.193),(qx+k*.125,qy+k*.247),.017*k,key)


def p_leg(s, a, b, d, k):
    a,b,d=map(s.p,(a,b,d))
    s.c.line(a,b,k*.112,INK)
    s.c.line(b,d,k*.099,INK)
    s.c.line((b[0]+k*.012,b[1]),(d[0]+k*.013,d[1]-k*.024),k*.037,(52,72,83))
    return d


def draw_arm(s, a, b, d, k, skin, back=False):
    a,b,d=map(s.p,(a,b,d))
    col=(46,95,105) if back else (58,119,125)
    s.c.line(a,b,k*.093,INK)
    s.c.line(b,d,k*.083,INK)
    s.c.line(a,b,k*.058,col)
    s.c.line(b,d,k*.050,col)
    s.c.ellipse(*d,k*.058,k*.049,INK)
    s.c.ellipse(*d,k*.040,k*.034,skin)


def draw_frame(frame, plan):
    c = Canvas(plan["width"],plan["height"],(12,19,31))
    shot,ticks,button,hold,light=state_at(frame,plan)
    s=Scene(c,camera_at(shot["camera"],frame))
    draw_set(s,frame,light)
    draw_switch(s,button,frame>=ticks["press"])
    draw_character(s,frame,ticks,button,hold,light)
    return c


SAMPLE_RATE = 48000


def sound_pcm(start, end, plan):
    """Render with absolute frame anchors so a range retains matching sound."""
    fps = plan["fps"]
    cues = {b["name"]: b["frame"]/fps for shot in plan["shots"] for b in shot["beats"]}
    sounds = [
        ("step-a", .210, 76, .108, .031),
        ("step-b", .230, 62, .104, .044),
        ("press", .126, 790, .137, .116),
        ("release", .095, 530, .031, .033),
        ("relay", .260, 115, .077, .048),
        ("reveal", 1.28, 57, .062, .006),
        ("backstep", .215, 93, .059, .048),
    ]
    event_data = [(cues[name], dur, freq, amp, grit, name) for name,dur,freq,amp,grit in sounds]
    pcm = array("h")
    for i in range(round(start*SAMPLE_RATE/fps), round(end*SAMPLE_RATE/fps)):
        t = i/SAMPLE_RATE
        value = .007*math.sin(math.tau*47*t) + .005*math.sin(math.tau*93*t + math.sin(t*3))
        for hit, dur, freq, amp, grit, name in event_data:
            d=t-hit
            if not 0<=d<dur:
                continue
            bits=(i*1664525+1013904223)&0xFFFFFFFF
            rough=((bits^(bits>>13)^(bits<<7))&65535)/32767.5-1
            rise=min(1,d/(.12 if name=="reveal" else .002))
            env=rise*(1-d/dur)**(1.3 if name=="reveal" else 3.4)
            wave1=math.sin(math.tau*freq*d*(1.05-.39*d/dur))
            wave2=math.sin(math.tau*(freq*1.61+9)*d)
            value+=env*(amp*(.76*wave1+.24*wave2)+grit*rough)
        pcm.append(round(32767*max(-1,min(1,value))))
    if sys.byteorder != "little":
        pcm.byteswap()
    return pcm.tobytes()


def encode(start, end, plan, output, ffmpeg, mute):
    cmd = [ffmpeg,"-hide_banner","-loglevel","error","-n",
           "-f","image2pipe","-framerate",str(plan["fps"]),"-vcodec","ppm","-i","-"]
    with tempfile.TemporaryDirectory(prefix="duunan-door-") as work:
        if not mute:
            audio=Path(work) / "sound.wav"
            with wave.open(str(audio),"wb") as wav:
                wav.setparams((1,2,SAMPLE_RATE,0,"NONE","not compressed"))
                wav.writeframes(sound_pcm(start,end,plan))
            cmd += ["-i",str(audio),"-map","0:v:0","-map","1:a:0","-c:a","aac","-b:a","96k"]
        cmd += ["-c:v","libx264","-crf","18","-pix_fmt","yuv420p",
                "-movflags","+faststart",str(output.resolve())]
        with subprocess.Popen(cmd,stdin=subprocess.PIPE) as process:
            for frame in range(start,end):
                process.stdin.write(draw_frame(frame,plan).ppm())
            process.stdin.close()
            if process.wait()!=0:
                raise RuntimeError("FFmpeg failed; inspect its error above")


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("--output", type=Path, default=Path("out/door-switch.mp4"))
    cmd.add_argument("--range", nargs=2, type=int, metavar=("START", "END"))
    cmd.add_argument("--frame", type=int, help="export one PPM frame; --output must end in .ppm")
    cmd.add_argument("--mute", action="store_true", help="export MP4 without generated sound")
    args = cmd.parse_args()
    try:
        plan = load_plan(HERE / "plan.json")
        output = args.output
        if args.frame is not None:
            if args.range or output.suffix.lower() != ".ppm" or not 0 <= args.frame < plan["duration_frames"]:
                raise ValueError("use --frame within timeline with a .ppm output and no --range")
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("xb") as f:
                f.write(draw_frame(args.frame, plan).ppm())
        else:
            start,end = args.range or (0,plan["duration_frames"])
            if not 0 <= start < end <= plan["duration_frames"] or output.suffix.lower() != ".mp4":
                raise ValueError("use a valid half-open --range and .mp4 output")
            if output.exists():
                raise FileExistsError(f"will not overwrite {output}")
            ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                raise FileNotFoundError("FFmpeg must be on PATH for MP4 rendering")
            output.parent.mkdir(parents=True, exist_ok=True)
            encode(start,end,plan,output,ffmpeg,args.mute)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Render failed: {exc}",file=sys.stderr)
        return 1
    print(f"Saved {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
