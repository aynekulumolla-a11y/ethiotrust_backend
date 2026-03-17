from abc import ABC, abstractmethod

class PaymentGateway(ABC):
    

    @abstractmethod
    def initialize_payment(self, amount, currency, email, first_name, last_name, tx_ref, callback_url):
        pass

    @abstractmethod
    def verify_payment(self, tx_ref):
       
        pass