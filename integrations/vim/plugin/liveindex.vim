" LiveIndex quickfix integration for Vim 9 and compatible builds.
if exists('g:loaded_liveindex') | finish | endif
let g:loaded_liveindex = 1

function! s:RunLiveIndex(arguments, allow_gaps) abort
  let command = [get(g:, 'liveindex_executable', 'liveindex'), '--db',
        \ get(g:, 'liveindex_database', getcwd() . '/.liveindex/index.db')]
  if exists('g:liveindex_model')
    call extend(command, ['--model', g:liveindex_model])
  endif
  let output = system(join(map(command + a:arguments, 'shellescape(v:val)')))
  if v:shell_error != 0 && !(a:allow_gaps && v:shell_error == 2)
    throw 'LiveIndex failed. ' . output
  endif
  return json_decode(output)
endfunction

function! s:FindLiveIndex(query, mode) abort
  let answer = s:RunLiveIndex(['search', '--json', '--mode', a:mode, '-k', '50', '--', a:query], 0)
  let matches = []
  let skipped = 0
  let files = {}
  for hit in answer.hits
    if empty(hit.root) || index(['code', 'text'], hit.kind) < 0
      continue
    endif
    let path = hit.key
    if !filereadable(path) || getbufvar(bufnr(path), '&modified')
      let skipped += 1
      continue
    endif
    if !has_key(files, path)
      let binary = readfile(path, 'b')
      let lines = readfile(path)
      let loaded = bufnr(path)
      if loaded > 0 && bufloaded(loaded) && getbufline(loaded, 1, '$') !=# lines
        let files[path] = ['', []]
      else
        let files[path] = [sha256(join(binary, "\n")), lines]
      endif
    endif
    let [digest, lines] = files[path]
    if digest !=# hit.digest || hit.line > len(lines)
      let skipped += 1
      continue
    endif
    let current = lines[hit.line - 1]
    let column = byteidxcomp(current, hit.column - 1)
    call add(matches, {'filename':path, 'lnum':hit.line, 'col':max([1, column+1]),
          \ 'text':trim(current)})
  endfor
  let title = printf('LiveIndex r%d  %s  (%d gaps, %d changed)', answer.revision, a:query, answer.gaps, skipped)
  call setqflist([], ' ', {'title':title, 'items':matches})
  if empty(matches)
    cclose
    echo title . '  No verified text locations'
  else
    botright copen
  endif
endfunction

function! s:SyncLiveIndex(path) abort
  let result = s:RunLiveIndex(['sync', '--', fnamemodify(a:path, ':p')], 1)
  echo printf('LiveIndex r%d  %d processed, %d removed, %d gaps',
        \ result.revision, result.processed, result.deleted, len(result.gaps))
endfunction

command! -nargs=+ LiveIndex call <SID>FindLiveIndex(<q-args>, 'hybrid')
command! -nargs=+ LiveIndexLiteral call <SID>FindLiveIndex(<q-args>, 'literal')
command! -nargs=+ LiveIndexIdentifier call <SID>FindLiveIndex(<q-args>, 'identifier')
command! -nargs=0 LiveIndexHere call <SID>FindLiveIndex(expand('<cword>'), 'identifier')
command! -nargs=1 -complete=dir LiveIndexSync call <SID>SyncLiveIndex(<f-args>)
