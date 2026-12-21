""" Copyright start
  Copyright (C) 2008 - 2026 Fortinet Inc.
  All rights reserved.
  FORTINET CONFIDENTIAL & FORTINET PROPRIETARY SOURCE CODE
  Copyright end """

from connectors.core.connector import Connector, get_logger, ConnectorError
from .operations import check_health, aws_iam_operations

logger = get_logger('aws-iam')


class AWSIAM(Connector):
    def execute(self, config, operation, params, **kwargs):
        try:
            logger.info('In execute() Operation:[{}]'.format(operation))
            action = aws_iam_operations.get(operation, None)
            if not action:
                logger.info('Unsupported operation [{}]'.format(operation))
                raise ConnectorError('Unsupported operation')
            return action(config, params)
        except Exception as err:
            logger.exception(err)
            if 'AccessDenied' in str(err):
                raise ConnectorError('An error occurred (AccessDenied) when calling the {0} operation: '
                                     'You are not authorized to perform this operation. {1}'.format(operation, err))
            raise ConnectorError(err)

    def check_health(self, config):
        return check_health(config)
