"""What has to be converted for the demo, as jobs that can run side by side: in the web page's workers (web/worker.js), or with the PC's Python
  port/venv/Scripts/python -X utf8 web/jobs.py <out folder> [job ...]      one after the other, prints seconds, keeps the list of disc files read in <out folder>/read.txt
A job is a list of steps, each a converter of tools/demake and its argument. Steps that need the files of earlier ones are in the same job.
"""
import builtins, contextlib, importlib, io, os, sys, time

MAPS = ['m08_00_00_00', 'm08_01_00_00', 'm08_02_00_00']
JOBS = {
    **{n: [('convert_map', n), ('convert_ai', n), ('convert_hit', n), ('nvm', n), ('convert_sfx', n), ('convert_event', n), ('convert_snd', n)] for n in MAPS},
    'moves': [('convert_chr', 'moves')],
    **{'p%d' % k: [('convert_chr', 'p%d' % k)] for k in range(10)},
    'faces': [('convert_chr', 'faces'), ('convert_face', None)],
    'enemies': [('convert_chr', n) for n in ('c1030', 'c2000', 'c2010', 'c2010b', 'c2020')] + [('convert_rag', None)],
    'phantoms': [('convert_chr', 'g0'), ('convert_chr', 'g1')],
    'dragon': [('convert_chr', 'c6050')],
    'things': [('convert_chr', n) for n in ('o0105_1', 'o0106_1', 'o0222_1', 'o0301', 'o0400', 's9010', 'bows')] + [('convert_shake', None)],
    'menus': [('convert_ui', None)],
    'loading': [('convert_loading', None)],
    'scene': [('convert_scene', 'scn080000'), ('convert_scene', 'scn080200'), ('convert_snd', 'title')],
}


def run(job, said=lambda line: None):
    """All steps of a job; what the converters print goes to said()"""
    for module, what in JOBS[job]:
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            m = importlib.import_module(module)
            if module == 'nvm':
                m.convert(what)
            elif module == 'convert_rag':
                for n, c in m.WHO.items():
                    m.convert(n, c)
            elif module == 'convert_ui':
                m.main(); m.main('title'); m.main('create'); m.main('opening')
            else:
                m.main(*([what] if what else []))
        said('%s %s' % (module, what or ''))


def finish(folder):
    """Packs what is there in place, as pack.py does"""
    from pack import PACKED, pack
    for n in os.listdir(folder):
        if n.endswith(PACKED):
            with open(os.path.join(folder, n), 'rb') as f:
                d = pack(f.read())
            with open(os.path.join(folder, n), 'wb') as f:
                f.write(d)


if __name__ == '__main__':
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.join(root, 'tools', 'demake'))
    import mapstats
    out, game = os.path.abspath(sys.argv[1]), mapstats.GAME
    mapstats.REPO = out
    os.makedirs(os.path.join(out, 'port', 'demake', 'data'), exist_ok=True)
    files, plain = set(), builtins.open

    def noted(f, *a, **k):
        if isinstance(f, str) and os.path.abspath(f).startswith(game):
            files.add(os.path.relpath(f, game).replace('\\', '/'))
        return plain(f, *a, **k)
    builtins.open = noted
    for job in sys.argv[2:] or JOBS:
        t = [time.time()]

        def said(line):
            print('%6.1f s  %s' % (time.time() - t[0], line), flush=True)
            t[0] = time.time()
        run(job, said)
        with plain(os.path.join(out, 'read-%s.txt' % job), 'w') as f:
            f.write('\n'.join(sorted(files)) + '\n')
