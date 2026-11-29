import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from setup import ROOT


EVIDENCE = ROOT / "docs/visual-review"
WIDTH, HEIGHT = 1280, 720
IVORY, INK, MUTED, ROSE = "#f8f5f0", "#25242a", "#5c5552", "#9e324a"


def font(size, bold=False):
    if os.name == "nt":
        filename = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / ("segoeuib.ttf" if bold else "segoeui.ttf")
    else:
        filename = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageFont.truetype(str(filename), size)


def wrap(draw, text, face, width):
    lines, line = [], ""
    for word in text.split():
        joined = f"{line} {word}".strip()
        if line and draw.textlength(joined, font=face) > width:
            lines.append(line)
            line = word
        else:
            line = joined
    return "\n".join([*lines, line])


def slide(output, image_name, title, notes, chapter):
    canvas = Image.new("RGB", (WIDTH, HEIGHT), IVORY)
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, WIDTH, 77), fill=INK)
    draw.text((48, 18), "AgentFlow", font=font(30, True), fill="white")
    draw.text((235, 27), "Demostración en una estación local", font=font(19), fill="#d8d2d5")
    draw.text((48, 123), chapter, font=font(18, True), fill=ROSE)
    draw.multiline_text((48, 160), wrap(draw, title, font(42, True), 346), font=font(42, True), fill=INK, spacing=2)
    draw.multiline_text((48, 345), wrap(draw, notes, font(23), 350), font=font(23), fill=MUTED, spacing=8)
    draw.line((48, 659, 1219, 659), fill="#dcd3cc", width=1)
    draw.text((48, 675), "Capturas de Edge con datos sintéticos", font=font(17), fill=MUTED)
    with Image.open(EVIDENCE / image_name) as screenshot:
        screenshot.thumbnail((785, 535), Image.Resampling.LANCZOS)
        left = 426 + (792 - screenshot.width) // 2
        top = 104 + (535 - screenshot.height) // 2
        draw.rounded_rectangle((left - 5, top - 5, left + screenshot.width + 5, top + screenshot.height + 5),
                               radius=8, fill="#ded6cd")
        canvas.paste(screenshot.convert("RGB"), (left, top))
    canvas.save(output)


def main(target):
    report = json.loads((ROOT / "evals/latest.json").read_text(encoding="utf-8"))
    chapters = [
        ("editor-1440.png", "Diseñá el flujo", "Conectá un disparador manual, la transformación, la condición y la salida. El inspector permite modificar cada nodo.", "Editor visual", 20),
        ("editor-published.png", "Publicá una versión", "Validá el grafo antes de publicar. Cada ejecución referencia la versión que recibió su entrada.", "Validación y versiones", 18),
        ("approval-pending.png", "Revisá lo crítico", "Un ticket marcado como crítico queda en pausa. El operador revisa el contenido y decide si la ejecución continúa.", "Aprobación humana", 19),
        ("execution-1280.png", "Consultá el resultado", "La ejecución completada conserva eventos ordenados, intentos y un artefacto JSON con su SHA-256.", "Historial y artefactos", 20),
        ("validation-error.png", "Detectá un flujo incompleto", "Un flujo sin salida se puede conservar como borrador. La validación impide publicarlo e indica qué hay que corregir.", "Fallo controlado", 19),
        ("execution-ollama.png", "Probá el modelo local",
         f"Qwen3.5:9b clasificó correctamente {report['correct']} de {report['cases']} tickets sintéticos. "
         f"El primer token en caliente registró un p95 de {report['warm_first_token_ms_p95']} ms en esta máquina.",
         "Inferencia con Ollama", 26),
    ]
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        entries = []
        for index, (image_name, title, notes, chapter, seconds) in enumerate(chapters):
            path = work / f"frame-{index}.png"
            slide(path, image_name, title, notes, chapter)
            entries.extend((f"file '{path.name}'", f"duration {seconds}"))
        entries.append(f"file '{path.name}'")
        (work / "sequence.txt").write_text("\n".join(entries) + "\n", encoding="ascii")
        subprocess.run(["ffmpeg", "-n", "-hide_banner", "-loglevel", "error", "-f", "concat", "-i", "sequence.txt",
                        "-c:v", "libx264", "-preset", "fast", "-tune", "stillimage", "-crf", "24", "-pix_fmt", "yuv420p",
                        "-r", "24", "-movflags", "+faststart", str(target)], cwd=work, check=True)
    print(f"Rendered {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=EVIDENCE / "agentflow-demo.mp4")
    main(parser.parse_args().output.resolve())
