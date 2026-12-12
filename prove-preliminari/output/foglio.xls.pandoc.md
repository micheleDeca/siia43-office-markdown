Traceback (most recent call last):
  File "<string>", line 1, in <module>
    import pypandoc, sys; print(pypandoc.convert_file(sys.argv[1], 'gfm'))
                                ~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^
  File "/home/claude/siia43/venv/lib/python3.13/site-packages/pypandoc/__init__.py", line 230, in convert_file
    return _convert_input(
        discovered_source_files,
    ...<9 lines>...
        sort_files=sort_files,
    )
  File "/home/claude/siia43/venv/lib/python3.13/site-packages/pypandoc/__init__.py", line 438, in _convert_input
    format, to = _validate_formats(format, to, outputfile)
                 ~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/claude/siia43/venv/lib/python3.13/site-packages/pypandoc/__init__.py", line 330, in _validate_formats
    raise RuntimeError(
    ...<3 lines>...
    )
RuntimeError: Invalid input format! Got "xls" but expected one of these: asciidoc, biblatex, bibtex, bits, commonmark, commonmark_x, creole, csljson, csv, djot, docbook, docx, dokuwiki, endnotexml, epub, fb2, gfm, haddock, html, ipynb, jats, jira, json, latex, man, markdown, markdown_github, markdown_mmd, markdown_phpextra, markdown_strict, mdoc, mediawiki, muse, native, odt, opml, org, pod, pptx, ris, rst, rtf, t2t, textile, tikiwiki, tsv, twiki, typst, vimwiki, xlsx, xml
