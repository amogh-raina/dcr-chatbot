"""Supported Flask application factory and Waitress entry point."""
import os


def create_app(settings=None):
    """Create the app; explicit settings are for isolated tests and embedding."""
    production = settings is None
    if production:
        from dcrai.release_config import activate_release
        release = activate_release(validate_secrets=True)
        from dcrai.health import knowledge_identity
        bundle = os.environ.get('KNOWLEDGE_BUNDLE_DIR')
        if not bundle:
            raise ValueError('Select a knowledge bundle with python -m dcrai.dev --bundle PATH')
        settings = {
            'graph_id': os.environ['DCR_GRAPH_ID'],
            'api_key': os.environ['API_KEY'],
            'token': os.environ.get('TOKEN') or os.environ['API_KEY'],
            'root_url': release['root_url'],
            'health_identity': knowledge_identity(bundle),
        }
    from dcrai.web.app import create_app as build_app
    return build_app(settings, enforce_release=production)


if __name__ == '__main__':
    import logging
    from waitress import serve

    logging.basicConfig(level=logging.INFO)
    serve(create_app(), host='0.0.0.0', port=8080, threads=8)
