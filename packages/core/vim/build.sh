#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
#
# Vim 9.2.1355
# LFS 13.0 Section 8.75

configure() {
    set -e
    # Change default location of vimrc to /etc
    echo '#define SYS_VIMRC_FILE "/etc/vimrc"' >> src/feature.h

    ./configure --prefix=/usr \
        --with-tlib=ncursesw \
        --enable-gui=no \
        --without-x \
        --without-wayland \
        --disable-canberra \
        --disable-libsodium \
        --disable-pixman
}

build() {
    set -e
    make -j${IGOS_JOBS}
}

check() {
    set -e
    # LFS: exclude test that requires curl/wget (not available during core build)
    sed '/test_plugin_glvs/d' -i src/testdir/Make_all.mak

    # Standard input is /dev/null; no terminal input is available. These cases
    # cannot run as written here; keep their failure names in the summary:
    # Test_autoindent_no_strip_after_cursorholdi()
    # Test_normal50_commandline()
    # Test_ccomplete_no_exec_via_tagfile_name()
    # Test_helptoc_fuzzy_multibyte()
    # Test_replay_charsearch_omap()
    # Test_window_minimal_size()
    # Keep a test from waiting on input, and retain its actual status.
    local test_runtime test_command
    test_runtime=$(mktemp -d /tmp/vim-test.XXXXXX)
    chmod 700 "$test_runtime"
    chown tester "$test_runtime"
    chown -R tester .
    printf -v test_command \
        'env -i PATH=/usr/bin:/bin HOME="$HOME" XDG_RUNTIME_DIR=%q TERM=xterm-256color LANG=en_US.UTF-8 /bin/bash -c %q' \
        "$test_runtime" 'env; exec make -j1 test'
    local test_status=0
    timeout --kill-after=10s 628s \
        su -s /bin/bash tester -c "$test_command" \
        </dev/null >vim-test.log 2>&1 || test_status=$?
    cat vim-test.log
    echo ""
    echo "=== Vim Test Summary (exit $test_status) ==="
    if [ -f src/testdir/test_result.log ]; then
        cat src/testdir/test_result.log
    elif [ -f src/testdir/test.log ]; then
        cat src/testdir/test.log
    fi
    rm -rf -- "$test_runtime"
    return "$test_status"
}

do_install() {
    set -e
    make DESTDIR="$DESTDIR" install

    # Symlinks: vi -> vim, man pages
    ln -sv vim "${DESTDIR}/usr/bin/vi"
    for L in "${DESTDIR}"/usr/share/man/{,*/}man1/vim.1; do
        ln -sv vim.1 "$(dirname "$L")/vi.1"
    done

    # Link documentation. vim's `make install` never creates /usr/share/doc,
    # so in DESTDIR staging the symlink's parent is absent — create it first
    # (on a live system it already exists; under staging it does not).
    mkdir -pv "${DESTDIR}/usr/share/doc"
    ln -sv ../vim/vim92/doc "${DESTDIR}/usr/share/doc/vim-9.2.1355"

    # Create system-wide vimrc
    mkdir -pv "${DESTDIR}/etc"
    cat > "${DESTDIR}/etc/vimrc" << 'VIMEOF'
" /etc/vimrc — InterGenOS system defaults
" Override any setting in ~/.vimrc
" To see what any option does:  :help 'option-name'

" Load Vim's built-in sensible defaults (incsearch, ruler, wildmenu,
" filetype detection, syntax highlighting, scrolloff, history=200)
source $VIMRUNTIME/defaults.vim
let skip_defaults_vim=1

" --- Core behavior ---
set nocompatible                    " Vim mode, not Vi compatibility
set backspace=indent,eol,start      " Backspace works everywhere in insert mode
set encoding=utf-8                  " Internal character encoding

" --- Display ---
set number                          " Show line numbers
set showcmd                         " Show partial commands in status line
set laststatus=2                    " Always show status line
set showmatch                       " Briefly highlight matching bracket
set wildmenu                        " Tab-completion menu for commands

" --- Search ---
set hlsearch                        " Highlight all search matches
set incsearch                       " Search as you type

" --- Indentation ---
set autoindent                      " Copy indent from current line on new line
set smarttab                        " Tab at line start uses shiftwidth

" --- Mouse ---
" Disabled so terminal paste works without issues.
" Enable with:  :set mouse=a
set mouse=

" --- Terminal colors ---
if (&term == "xterm") || (&term == "putty") || (&term =~# '256color')
  set background=dark
endif

" --- File safety ---
" Centralize swap and undo files (dirs created automatically)
silent! call mkdir($HOME . '/.vim/swap', 'p')
silent! call mkdir($HOME . '/.vim/undodir', 'p')
set directory=~/.vim/swap//         " Swap files in one place
set undofile                        " Persistent undo across sessions
set undodir=~/.vim/undodir          " Undo files in one place
VIMEOF
}
