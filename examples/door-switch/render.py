"""Render a deterministic, silent 2.5D miniature with stdlib Python + FFmpeg."""
import argparse
import math
import shutil
import subprocess
import sys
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


INK = (27, 33, 52)
PAPER = (250, 233, 199)
TEAL = (48, 159, 149)


def draw_frame(frame, plan):
    w, h = plan["width"], plan["height"]
    c = Canvas(w, h, (17, 22, 37))
    shot = next(shot for shot in plan["shots"] if shot["start"] <= frame < shot["end"])
    ticks = {beat["name"]: beat["frame"] for sh in plan["shots"] for beat in sh["beats"]}
    # Timed poses are explicit deterministic camera presets, not wall-clock animation.
    cam_x, cam_y, focal = {
        "wide": (-0.34, 1.53, 403),
        "contact": (-0.29, 1.47, 462),
        "reveal": (0.11 + .17 * ease(72, 113, frame), 1.53, 420),
    }[shot["camera"]]

    def p(world):
        x, y, z = world
        return (w * .5 + (x-cam_x) * focal/z, h * .45 + (cam_y-y) * focal/z)

    def surface(points, color):
        c.poly([p(q) for q in points], color)

    room_z = 5.5
    surface([(-3,0,room_z),(3,0,room_z),(3,4,room_z),(-3,4,room_z)], (44,56,81))
    surface([(-3,0,1),(-3,0,room_z),(-3,4,room_z),(-3,4,1)], (34,43,64))
    surface([(3,0,room_z),(3,0,1),(3,4,1),(3,4,room_z)], (36,44,65))
    surface([(-3,0,1),(3,0,1),(3,0,room_z),(-3,0,room_z)], (68,67,84))
    for i in range(-3, 4):
        c.line(p((i,0,1)), p((i,0,room_z)), 1.2, (52,52,69))
    for z in (1.4,1.9,2.4,2.9,3.4,3.9,4.4,4.9):
        c.line(p((-3,0,z)), p((3,0,z)), 1.2, (52,52,69))
    c.line(p((-3,0.08,room_z)),p((3,0.08,room_z)),5,(31,37,55))

    # Door lives at a fixed position; the reveal changes only illumination.
    za = 5.48
    surface([(.41,0,za),(1.99,0,za),(1.99,2.77,za),(.41,2.77,za)], INK)
    surface([(.50,.05,za),(1.91,.05,za),(1.91,2.69,za),(.50,2.69,za)], (108,77,79))
    surface([(.68,.37,za),(1.73,.37,za),(1.73,2.47,za),(.68,2.47,za)], (91,61,69))
    surface([(.76,.46,za),(1.65,.46,za),(1.65,2.38,za),(.76,2.38,za)], (101,68,73))
    c.ellipse(*p((1.70,1.2,za)), 4.5, 4.5, (215,162,92))
    if frame >= ticks["reveal"]:
        t = .25 + .75 * ease(ticks["reveal"], ticks["reaction"], frame)
        color = tuple(round(x) for x in blend((86,72,86),(245,180,93),t))
        surface([(.50,0,za),(1.91,0,za),(2.41,0,4.13),(.04,0,4.13)], color)
        c.line(p((.50,.045,za)),p((1.91,.045,za)),3.3,(255,232,163))

    # The button surface and the contacting fingertip use the same world point.
    contact = (.16, 1.17, 3.40)
    sx, sy = p(contact)
    bottom = p((.16,.0,3.40))
    c.ellipse(*bottom, 23, 6, (47,49,67))
    c.line(bottom, (sx,sy), 9, INK)
    c.line((bottom[0]-1,bottom[1]-3),(sx-1,sy), 4, (125,116,117))
    c.ellipse(sx,sy,18,19,INK)
    c.ellipse(sx,sy,15,16,(111,93,96))
    led = (236,180,95) if frame >= ticks["press"] else (166,119,109)
    c.ellipse(sx+1,sy,7,7,led)

    # Paper character uses a plane in the world, but feet, palm and shadow
    # share the room's projection. A real engine may use rigged constraints.
    cx, z = -.86, 3.16
    hip, shoulder = p((cx,.67,z)), p((cx,1.20,z))
    head = p((cx,1.57,z))
    scale = focal/z
    c.ellipse(*p((cx,.00,z)), scale*.31, scale*.065, (41,43,61))
    for offset in (-.13,.13):
        a,b = p((cx+offset*.5,.72,z)),p((cx+offset,.04,z))
        c.line(a,b,scale*.077,INK)
        c.line(b,(b[0]+scale*.055,b[1]),scale*.084,INK)
    mid = blend(hip, shoulder, .52)
    c.ellipse(*mid,scale*.26,scale*.32,INK)
    c.ellipse(*mid,scale*.231,scale*.29,TEAL)
    c.line(p((cx-.16,1.14,z)),p((cx-.24,.72,z)),scale*.065,INK)
    c.ellipse(*p((cx-.24,.72,z)),scale*.044,scale*.043,PAPER)

    rest = (cx+.26,.77,z)
    reach = ease(ticks["reach"],ticks["contact"],frame)
    recover = ease(ticks["press"],ticks["release"],frame)
    palm = p(blend(rest,contact,reach*(1-recover)))
    start = p((cx+.17,1.16,z))
    elbow = blend(start,palm,.51)
    elbow = (elbow[0], elbow[1]+scale*.055*(1-reach*(1-recover)))
    c.line(start,elbow,scale*.067,INK)
    c.line(elbow,palm,scale*.067,INK)
    c.ellipse(*palm,scale*.051,scale*.051,INK)
    c.ellipse(*palm,scale*.035,scale*.035,PAPER)

    x,y = head
    c.ellipse(x,y,scale*.28,scale*.29,INK)
    c.ellipse(x,y+scale*.015,scale*.25,scale*.25,PAPER)
    c.poly([(x-.27*scale,y-.04*scale),(x-.22*scale,y-.25*scale),
            (x+.17*scale,y-.25*scale),(x+.28*scale,y-.09*scale),
            (x+.09*scale,y-.13*scale),(x-.03*scale,y-.06*scale),
            (x-.09*scale,y-.125*scale)],INK)
    eye = .04 if frame >= ticks["notice"] else .018
    for off in (-.085,.072):
        c.ellipse(x+scale*(off+eye),y+scale*.025,scale*.022,scale*.028,INK)
    c.ellipse(x+scale*.045,y+scale*.14,scale*.029,
              scale*(.035 if frame >= ticks["reaction"] else .01),INK)

    return c


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("--output", type=Path, default=Path("out/door-switch.mp4"))
    cmd.add_argument("--range", nargs=2, type=int, metavar=("START", "END"))
    cmd.add_argument("--frame", type=int, help="export one PPM frame; --output must end in .ppm")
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
            invocation = [ffmpeg,"-hide_banner","-loglevel","error","-n",
                          "-f","image2pipe","-framerate",str(plan["fps"]),"-vcodec","ppm","-i","-",
                          "-an","-c:v","libx264","-crf","18","-pix_fmt","yuv420p",
                          "-movflags","+faststart",str(output.resolve())]
            with subprocess.Popen(invocation, stdin=subprocess.PIPE) as process:
                for frame in range(start,end):
                    process.stdin.write(draw_frame(frame,plan).ppm())
                process.stdin.close()
                if process.wait() != 0:
                    raise RuntimeError("FFmpeg failed; inspect its error above")
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Render failed: {exc}",file=sys.stderr)
        return 1
    print(f"Saved {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
