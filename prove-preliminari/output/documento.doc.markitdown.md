Traceback (most recent call last):
  File "<string>", line 1, in <module>
    from markitdown import MarkItDown; import sys; print(MarkItDown().convert(sys.argv[1]).text_content)
                                                         ~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^
  File "/home/claude/siia43/venv/lib/python3.13/site-packages/markitdown/_markitdown.py", line 378, in convert
    return self.convert_local(source, stream_info=stream_info, **kwargs)
           ~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/claude/siia43/venv/lib/python3.13/site-packages/markitdown/_markitdown.py", line 432, in convert_local
    return self._convert(file_stream=fh, stream_info_guesses=guesses, **kwargs)
           ~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/claude/siia43/venv/lib/python3.13/site-packages/markitdown/_markitdown.py", line 662, in _convert
    return self._convert_with_context(
           ~~~~~~~~~~~~~~~~~~~~~~~~~~^
        file_stream=file_stream,
        ^^^^^^^^^^^^^^^^^^^^^^^^
        stream_info_guesses=stream_info_guesses,
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
        **kwargs,
        ^^^^^^^^^
    )
    ^
  File "/home/claude/siia43/venv/lib/python3.13/site-packages/markitdown/_markitdown.py", line 761, in _convert_with_context
    raise UnsupportedFormatException(
        "Could not convert stream to Markdown. No converter attempted a conversion, suggesting that the filetype is simply not supported."
    )
markitdown._exceptions.UnsupportedFormatException: Could not convert stream to Markdown. No converter attempted a conversion, suggesting that the filetype is simply not supported.
