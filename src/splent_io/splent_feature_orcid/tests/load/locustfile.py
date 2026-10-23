from locust import HttpUser, TaskSet, task
from splent_framework.environment.host import get_host_for_locust_testing


class OrcidBehavior(TaskSet):
    def on_start(self):
        self.index()

    @task
    def index(self):
        # The login page, where the ORCID button is: the button itself goes
        # to ORCID, which a load test must not reach.
        response = self.client.get("/login")

        if response.status_code != 200:
            print(f"Orcid entry page failed: {response.status_code}")


class OrcidUser(HttpUser):
    tasks = [OrcidBehavior]
    min_wait = 5000
    max_wait = 9000
    host = get_host_for_locust_testing()
