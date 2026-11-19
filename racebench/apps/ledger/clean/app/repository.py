from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import Account


class AccountRepository:
    """Repository class encapsulating database operations on accounts."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def find_by_account_number(self, account_number: str) -> Account | None:
        stmt = select(Account).where(Account.account_number == account_number)
        return self.session.execute(stmt).scalar_one_or_none()

    def create(self, account_number: str, name: str, balance: int = 1000) -> Account | None:
        stmt = insert(Account).values(account_number=account_number, name=name, balance=balance)
        try:
            res = self.session.execute(stmt.returning(Account.id))
            self.session.flush()
            return Account(
                id=res.scalar_one(), account_number=account_number, name=name, balance=balance
            )
        except IntegrityError:
            self.session.rollback()
            return None
