# -*- coding: utf-8 -*-
"""Точка входа агента: окно в трее (Windows 7), служба или процесс службы."""

import sys


def run_special_mode() -> bool:
    """Служебные режимы не загружают оконную библиотеку. True - режим обработан."""
    args = sys.argv[1:]
    if "--service" in args:
        from src.client.service import run_service
        run_service()
    elif "--core" in args:
        from src.client.service import run_core
        run_core()
    elif "--install-service" in args:
        from src.client.service import install_service
        sys.exit(install_service())
    elif "--password" in args:
        from src.common.tk_paths import fix_tk_paths
        fix_tk_paths()
        from src.client.client_app_win7 import password_main
        password_main()
    elif "--disable-service" in args:
        from src.client.service import disable_service
        sys.exit(disable_service())
    elif "--uninstall-service" in args:
        from src.client.service import uninstall_service
        sys.exit(uninstall_service())
    else:
        return False
    return True


if __name__ == "__main__":
    if not run_special_mode():
        from src.common.tk_paths import fix_tk_paths
        fix_tk_paths()
        from src.client.client_app_win7 import main
        main()
