" Run with vim -Nu NONE -i NONE -n -es -S tests/vim_smoke.vim in the checkout.
set encoding=utf-8 nomodeline noautoread
let s:work = fnamemodify(tempname(), ':p')
call mkdir(s:work, 'p')
let s:file = s:work . '/tide station.py'
let g:liveindex_database = s:work . '/data.db'
source integrations/vim/plugin/liveindex.vim
try
  call writefile(['# test', 'π = 2; verify_offset(sample)', 'print(π)'], s:file)
  execute 'LiveIndexSync ' . fnameescape(s:work)
  LiveIndexLiteral verify_offset
  call assert_equal(1, len(getqflist()))
  call assert_equal(2, getqflist()[0].lnum)
  call assert_equal(9, getqflist()[0].col)
  cfirst
  call assert_equal(2, line('.'))
  call assert_equal(9, col('.'))
  LiveIndexHere
  call assert_equal(1, len(getqflist()))
  call writefile(['changed'], s:file)
  LiveIndexLiteral verify_offset
  call assert_equal(0, len(getqflist()))
  call assert_match('1 changed', getqflist({'title':1}).title)
  execute 'LiveIndexSync ' . fnameescape(s:work)
  LiveIndexLiteral verify_offset
  call assert_equal(0, len(getqflist()))
  call assert_match('r2', getqflist({'title':1}).title)
  " Disk and index now agree, but the unmodified loaded buffer is still older.
  call writefile(['new_word', 'needle(place)'], s:file)
  execute 'LiveIndexSync ' . fnameescape(s:work)
  LiveIndexLiteral needle
  call assert_equal(0, len(getqflist()))
  call assert_match('1 changed', getqflist({'title':1}).title)
  execute 'edit! ' . fnameescape(s:file)
  LiveIndexLiteral needle
  call assert_equal(1, len(getqflist()))
  cfirst
  call assert_equal('needle(place)', getline('.'))
  call setline(2, 'unsaved work')
  LiveIndexLiteral needle
  call assert_equal(0, len(getqflist()))
catch
  call add(v:errors, v:exception . ' at ' . v:throwpoint)
endtry
if !empty(v:errors)
  call writefile(v:errors, '/dev/stderr')
  cquit 1
endif
qa!
