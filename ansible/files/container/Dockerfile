FROM node:26-bookworm-slim AS node

FROM ubuntu:24.04

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      bash ca-certificates curl docker-buildx docker-compose-v2 docker.io git gzip less libatomic1 libc6 \
      libstdc++6 locales openssh-server procps python3 python3-pip python3-venv socat sudo tar tmux vim zsh \
    && curl -fsSL -o /etc/apt/keyrings/githubcli-archive-keyring.gpg https://cli.github.com/packages/githubcli-archive-keyring.gpg \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
      > /etc/apt/sources.list.d/github-cli.list \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends gh \
    && apt-get clean \
    && locale-gen en_US.UTF-8 ja_JP.UTF-8 \
    && useradd --create-home --uid 10001 --user-group --shell /usr/bin/zsh developer \
    && usermod --append --groups docker developer \
    && printf '%s\n' 'developer ALL=(root) NOPASSWD: ALL' > /etc/sudoers.d/developer \
    && chmod 0440 /etc/sudoers.d/developer \
    && visudo -cf /etc/sudoers \
    && printf '%s\n' 'export PATH="$HOME/.local/bin:$PATH"' >> /etc/zsh/zshenv \
    && install -d -m 0755 /run/sshd /run/dev-ssh /workspace

COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

# Shell, editor and terminal multiplexer settings.
COPY --chown=developer:developer dotfiles/zsh /home/developer/.zsh
COPY --chown=developer:developer dotfiles/vim /home/developer/.vim
COPY --chown=developer:developer dotfiles/tmux /home/developer/.tmux

# Everything below lives in the developer's home so it can be updated without sudo.
USER developer

RUN mv ~/.zsh/dot.p10k.zsh ~/.zsh/.p10k.zsh \
    && ln -s .zsh/dot.zshrc ~/.zshrc \
    && ln -s .vim/dot.vimrc ~/.vimrc \
    && ln -s .tmux/dot.tmux.conf ~/.tmux.conf \
    && printf '%s\n' 'prefix=${HOME}/.local' > ~/.npmrc

# Install zsh plugins now so that the first login does not download anything.
RUN TERM=xterm-256color zsh -ic exit \
    && for plugin in zsh-users---zsh-autosuggestions zsh-users---zsh-completions \
         zdharma-continuum---fast-syntax-highlighting zdharma-continuum---history-search-multi-word \
         romkatv---powerlevel10k; do \
         test -d ~/.local/share/zinit/plugins/$plugin || exit 1; \
       done \
    && ~/.local/share/zinit/plugins/romkatv---powerlevel10k/gitstatus/install

# vim-plug is pinned. The first run reports the missing colorscheme, so check the result instead.
RUN curl -fsSL --create-dirs -o ~/.vim/autoload/plug.vim \
      https://raw.githubusercontent.com/junegunn/vim-plug/0.15.0/plug.vim \
    && { vim -es -i NONE -u ~/.vimrc -c 'PlugInstall --sync' -c 'qa!' || true; } \
    && for plugin in indentLine vim-template tcomment_vim lexima.vim vim-airline vim-atom-dark nerdtree; do \
         test -d ~/.vim/plugged/$plugin || exit 1; \
       done

RUN git clone --depth 1 https://github.com/tmux-plugins/tpm ~/.tmux/plugins/tpm \
    && ~/.tmux/plugins/tpm/bin/install_plugins \
    && test -d ~/.tmux/plugins/tmux

RUN curl -fsSL -o /tmp/claude-install.sh https://claude.ai/install.sh \
    && bash /tmp/claude-install.sh \
    && rm /tmp/claude-install.sh \
    && export PATH="$HOME/.local/bin:$PATH" \
    && npm install -g @openai/codex \
    && npm cache clean --force \
    && claude --version \
    && codex --version \
    && rm -rf ~/.claude ~/.claude.json ~/.codex

# gh sends its requests as plain HTTP to this socket, which container-entrypoint connects to the GitHub proxy.
RUN gh config set http_unix_socket /run/github-proxy.sock

USER root
# System-wide defaults leave ~/.gitconfig to each developer.
RUN git config --system init.defaultBranch main \
    && git config --system pull.rebase false
COPY codex-config.toml /etc/codex/config.toml
COPY container-entrypoint.sh /usr/local/bin/container-entrypoint
RUN chmod 0755 /usr/local/bin/container-entrypoint \
    && chmod 0644 /etc/codex/config.toml
WORKDIR /workspace
EXPOSE 22
ENTRYPOINT ["/usr/local/bin/container-entrypoint"]
