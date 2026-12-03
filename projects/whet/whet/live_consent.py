"""Independent local user interaction; no persisted or plan-generated approval."""
import secrets
from .catalog import InputError


def confirmation_nonce():
    return secrets.token_hex(12)


def open_tty():
    return open('/dev/tty', 'r+', encoding='utf-8', buffering=1)


def confirm_live(plan, *, tty_factory=None, nonce=None):
    from .improve import BudgetError
    nonce = confirmation_nonce() if nonce is None else nonce
    try:
        with (tty_factory or open_tty)() as tty:
            if not tty.isatty():
                raise BudgetError('independent local TTY approval required')
            fingerprint = plan['fingerprint']
            c = plan['config']
            tty.write('LIVE API execution approval\n')
            tty.write('Provider/model: '+c['provider']+' / '+c['model']+'\n')
            tty.write('Credential SHA-256: '+c['credential_sha256']+'\n')
            tty.write('Scope/repository: '+str(c.get('input_scope'))+' / '+str(c.get('repository'))+'\n')
            tty.write('Maximum USD: '+str(c['budget_usd'])+'\n')
            tty.write('Plan SHA-256: '+fingerprint+'\n')
            expected = 'LIVE '+fingerprint+' '+nonce
            tty.write('To approve this process, type exactly: '+expected+'\n')
            tty.flush()
            if tty.readline().rstrip('\r\n') != expected:
                raise BudgetError('local LIVE confirmation declined')
            return True
    except (OSError, EOFError, KeyError, InputError):
        raise BudgetError('independent local TTY approval unavailable') from None
