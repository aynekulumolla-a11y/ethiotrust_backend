from abc import ABC, abstractmethod

class PaymentGateway(ABC):
    """
    ለማንኛውም የክፍያ Gateway (Chapa, Telebirr, etc.) መነሻ የሆነ Interface።
    """

    @abstractmethod
    def initialize_payment(self, amount, currency, email, first_name, last_name, tx_ref, callback_url):
        """ክፍያ ለመጀመር የሚያስፈልግ ግዴታ ዘዴ"""
        pass

    @abstractmethod
    def verify_payment(self, tx_ref):
        """የተከፈለውን ክፍያ ለማረጋገጥ የሚያስፈልግ ግዴታ ዘዴ"""
        pass