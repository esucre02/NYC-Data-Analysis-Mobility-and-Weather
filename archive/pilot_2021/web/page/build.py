import pathlib
hours = "\n".join(f'<option value="{h}">{h:02d}:00–{h:02d}:59</option>' for h in range(24))
html = pathlib.Path(__file__).with_name("index.template.html").read_text().replace("{{HOUR_OPTIONS}}", hours)
pathlib.Path(__file__).with_name("index.html").write_text(html)
print(len(html))
