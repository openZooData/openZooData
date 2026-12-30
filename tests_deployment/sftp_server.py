"""Ein kleiner SFTP-Server für Tests. Seine Wurzel ist ein Verzeichnis."""

import contextlib
import os
import socket
import threading

import paramiko

USER, PASSWORD = "ablage", "Geheim!-nur-im-Test"


class _Auth(paramiko.ServerInterface):
    def __init__(self, state):
        self.state = state

    def check_auth_password(self, username, password):
        self.state.logins += 1
        ok = (username, password) == (USER, PASSWORD)
        return paramiko.AUTH_SUCCESSFUL if ok else paramiko.AUTH_FAILED

    def get_allowed_auths(self, username):
        return "password"

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED


class _Handle(paramiko.SFTPHandle):
    def stat(self):
        return paramiko.SFTPAttributes.from_stat(os.fstat(self.writefile.fileno()))


class _Files(paramiko.SFTPServerInterface):
    def __init__(self, server, state):
        super().__init__(server)
        self.state = state

    def _path(self, path):
        return os.path.join(self.state.root, self.canonicalize(path).lstrip("/"))

    def _do(self, action, *args):
        try:
            action(*args)
        except OSError as error:
            return paramiko.SFTPServer.convert_errno(error.errno)
        return paramiko.SFTP_OK

    def stat(self, path):
        try:
            return paramiko.SFTPAttributes.from_stat(os.stat(self._path(path)))
        except OSError as error:
            return paramiko.SFTPServer.convert_errno(error.errno)

    lstat = stat

    def open(self, path, flags, attr):
        if self.state.broken and self.state.broken in path:
            return paramiko.SFTP_FAILURE
        try:
            handle = _Handle(flags)
            handle.writefile = handle.readfile = open(self._path(path), "w+b")
        except OSError as error:
            return paramiko.SFTPServer.convert_errno(error.errno)
        self.state.uploads.append(os.path.normpath(path).lstrip("/").removesuffix(".part"))
        return handle

    def mkdir(self, path, attr):
        return self._do(os.mkdir, self._path(path))

    def remove(self, path):
        return self._do(os.remove, self._path(path))

    def chattr(self, path, attr):
        return self._do(os.chmod, self._path(path), attr.st_mode)

    def posix_rename(self, old, new):
        return self._do(os.replace, self._path(old), self._path(new))


class SftpServer:
    def __init__(self, root):
        self.root, self.logins, self.uploads, self.broken = str(root), 0, [], None
        self.key = paramiko.RSAKey.generate(2048)
        self.socket = socket.socket()
        self.socket.bind(("127.0.0.1", 0))
        self.socket.listen()
        self.port = self.socket.getsockname()[1]
        self.transports = []
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                connection, _ = self.socket.accept()
            except OSError:
                return
            transport = paramiko.Transport(connection)
            transport.add_server_key(self.key)
            transport.set_subsystem_handler("sftp", paramiko.SFTPServer, _Files, self)
            with contextlib.suppress(paramiko.SSHException, EOFError, OSError):
                transport.start_server(server=_Auth(self))
            self.transports.append(transport)

    def env(self):
        return {
            "PUBLISH_SFTP_HOST": "127.0.0.1", "PUBLISH_SFTP_PORT": str(self.port),
            "PUBLISH_SFTP_USER": USER, "PUBLISH_SFTP_PASSWORD": PASSWORD,
            "PUBLISH_SFTP_HOSTKEY": f"{self.key.get_name()} {self.key.get_base64()}",
            "PUBLIC_DELIVERY_URL": "https://ablage.example",
        }

    def close(self):
        self.socket.close()
        for transport in self.transports:
            transport.close()
