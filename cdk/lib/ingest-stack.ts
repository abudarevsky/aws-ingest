import { Duration, RemovalPolicy, Stack, StackProps } from 'aws-cdk-lib';
import { Construct } from 'constructs';
import * as apigw from 'aws-cdk-lib/aws-apigateway';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as lambdaEventSources from 'aws-cdk-lib/aws-lambda-event-sources';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as sqs from 'aws-cdk-lib/aws-sqs';
import * as ddb from 'aws-cdk-lib/aws-dynamodb';

// --- OpenSearch (optional): uncomment to enable
// import * as os from 'aws-cdk-lib/aws-opensearchservice';
// import * as iam from 'aws-cdk-lib/aws-iam';

export class IngestStack extends Stack {
  constructor(scope: Construct, id: string, props?: StackProps) {
    super(scope, id, props);

    // Buckets
    const rawBucket = new s3.Bucket(this, 'RawBucket', {
      lifecycleRules: [
        { transitions: [{ storageClass: s3.StorageClass.GLACIER, transitionAfter: Duration.days(30) }] }
      ],
      removalPolicy: RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED
    });

    // Queues
    const dlq = new sqs.Queue(this, 'DLQ', { retentionPeriod: Duration.days(14) });
    const queue = new sqs.Queue(this, 'IngestQueue', {
      visibilityTimeout: Duration.seconds(60),
      deadLetterQueue: { queue: dlq, maxReceiveCount: 5 }
    });

    // Tables
    const deviceTable = new ddb.Table(this, 'DeviceEvents', {
      partitionKey: { name: 'event_id', type: ddb.AttributeType.STRING },
      billingMode: ddb.BillingMode.PAY_PER_REQUEST,
      removalPolicy: RemovalPolicy.DESTROY,
      pointInTimeRecovery: true
    });

    const aggTable = new ddb.Table(this, 'Aggregates', {
      partitionKey: { name: 'pk', type: ddb.AttributeType.STRING },
      sortKey: { name: 'sk', type: ddb.AttributeType.STRING },
      billingMode: ddb.BillingMode.PAY_PER_REQUEST,
      removalPolicy: RemovalPolicy.DESTROY,
      pointInTimeRecovery: true
    });

    // Lambdas
    const commonEnv = {
      RAW_BUCKET: rawBucket.bucketName,
      DEVICE_TABLE: deviceTable.tableName,
      AGG_TABLE: aggTable.tableName
    };

    const ingestFn = new lambda.Function(this, 'IngestFn', {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'ingest.handler',
      code: lambda.Code.fromAsset('../lambda'),
      environment: {
        ...commonEnv,
        QUEUE_URL: queue.queueUrl
      },
      timeout: Duration.seconds(10),
      memorySize: 256
    });
    rawBucket.grantWrite(ingestFn);
    queue.grantSendMessages(ingestFn);

    const processFn = new lambda.Function(this, 'ProcessFn', {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'process.handler',
      code: lambda.Code.fromAsset('../lambda'),
      environment: commonEnv,
      timeout: Duration.seconds(60),
      memorySize: 512
    });
    rawBucket.grantRead(processFn);
    deviceTable.grantWriteData(processFn);
    aggTable.grantReadWriteData(processFn);

    processFn.addEventSource(new lambdaEventSources.SqsEventSource(queue, { batchSize: 5 }));

    const metricsFn = new lambda.Function(this, 'MetricsFn', {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'metrics.handler',
      code: lambda.Code.fromAsset('../lambda'),
      environment: { AGG_TABLE: aggTable.tableName },
      timeout: Duration.seconds(10),
      memorySize: 256
    });
    aggTable.grantReadData(metricsFn);

    // API Gateway
    const api = new apigw.RestApi(this, 'IngestApi', {
      deployOptions: { stageName: 'prod' }
    });
    const ingestRes = api.root.addResource('ingest');
    ingestRes.addMethod('POST', new apigw.LambdaIntegration(ingestFn));

    const metricsRes = api.root.addResource('metrics');
    metricsRes.addMethod('GET', new apigw.LambdaIntegration(metricsFn));

    // CORS (simple)
    api.root.addCorsPreflight({
      allowOrigins: ['*'],
      allowMethods: ['GET', 'POST', 'OPTIONS'],
      allowHeaders: ['*']
    });

    // --- OpenSearch (optional): managed ELK for search & on-demand aggs
    // const enableOpenSearch = false; // set to true when you want OS
    // if (enableOpenSearch) {
    //   const domain = new os.Domain(this, 'OsDomain', {
    //     version: os.EngineVersion.OPENSEARCH_2_13,
    //     capacity: { dataNodes: 2, dataNodeInstanceType: 't3.small.search' },
    //     ebs: { volumeSize: 20 },
    //     zoneAwareness: { enabled: false },
    //     fineGrainedAccessControl: { masterUserName: 'admin' },
    //     encryptionAtRest: { enabled: true },
    //     nodeToNodeEncryption: true,
    //     enforceHttps: true,
    //     removalPolicy: RemovalPolicy.DESTROY
    //   });
    //   domain.grantWrite(processFn); // allow processor to index documents
    //   // Expose endpoint as output if needed
    // }
  }
}