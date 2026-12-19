import pytest

from run_news_application_observer import verify_database_network


@pytest.mark.parametrize("drift", [None, "network", "external", "endpoint", "port", "stopped"])
def test_observer_requires_exact_internal_database_binding(drift):
    name = "fixture-news"
    network_id, container_id, endpoint_id = "a" * 64, "b" * 64, "c" * 64
    network = {"Name": name, "Id": network_id, "Internal": True, "Driver": "bridge",
               "Containers": {container_id: {"EndpointID": endpoint_id}}}
    container = {"Id": container_id, "State": {"Running": True}, "HostConfig": {"PortBindings": {}},
                 "NetworkSettings": {"Networks": {name: {"NetworkID": network_id, "EndpointID": endpoint_id}}}}
    if drift == "network":
        network["Id"] = "d" * 64
    elif drift == "external":
        network["Internal"] = False
    elif drift == "endpoint":
        network["Containers"][container_id]["EndpointID"] = "d" * 64
    elif drift == "port":
        container["HostConfig"]["PortBindings"] = {"5432/tcp": [{"HostPort": "5432"}]}
    elif drift == "stopped":
        container["State"]["Running"] = False
    if drift is None:
        verify_database_network(network, container, name=name, network_id=network_id, container_id=container_id)
    else:
        with pytest.raises(ValueError, match="NEWS_OBSERVER_DATABASE_BINDING_INVALID"):
            verify_database_network(network, container, name=name, network_id=network_id, container_id=container_id)
