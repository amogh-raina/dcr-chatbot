# Private demo on EC2 and CloudFront

The deployment targets one `t3.micro` in Stockholm (`eu-north-1`) with Amazon Linux 2023, a private CloudFront VPC origin and a managed `cloudfront.net` HTTPS URL. The app and retrieval service share the host. Nginx forwards the DCR effect path to retrieval and other requests to the app. The app enforces Basic access and retrieval enforces its API key. Deployment and host replacement can interrupt the demo's process-local sessions.

The indicative 730-hour baseline is about **$13/month**. The working estimate uses $7.88 for the instance, $3.65 for one public IPv4 address and $1.34 for 16 GiB of gp3. Confirm regional EC2 and EBS rates and account pricing before provisioning. CloudFront pay-as-you-go usage, ECR/S3, provider calls, taxes and transfer are separate. CloudFront does not apply an extra VPC-origin fee on pay-as-you-go usage. Its flat-rate plan feature set and charges are separate. [EC2 prices](https://aws.amazon.com/ec2/pricing/on-demand/), [EBS prices](https://aws.amazon.com/ebs/pricing/), [VPC pricing](https://aws.amazon.com/vpc/pricing/), [CloudFront VPC origins](https://aws.amazon.com/about-aws/whats-new/2024/11/amazon-cloudfront-vpc-origins/), [CloudFront pricing FAQ](https://aws.amazon.com/cloudfront/faqs/).

The infrastructure and release checks are prepared locally. AWS account access, CloudFormation service validation, private routing, provisioning, remote rollback and the hosted DCR effect remain unverified.

## Infrastructure and first release

1. Provision [infrastructure.yaml](infrastructure.yaml) in `eu-north-1` with IAM acknowledgement. Pass the GitHub `OWNER/REPO` and a reviewed Compose Linux x86-64 version at or above v2.30 with its independently verified SHA-256. If the account already has a GitHub OIDC provider, set `ExistingGitHubOIDCProviderArn`. The stack creates the instance, private artifact bucket, immutable-tag ECR repository and scoped roles.

2. The instance's primary interface stays in a private subnet. Its second interface sits in a public subnet in the same Availability Zone, with one Elastic IP and no inbound rules. The route service selects the second interface for outbound connections to SSM, ECR and model providers. The connected private route serves CloudFront replies. Both interface security groups start with no inbound rules. Once CloudFront creates the service security group in the stack VPC, set `CloudFrontServiceSecurityGroupId` on the stack so only that group can reach port 80 on the private origin. Verify egress, SSM, IMDS and CloudFront ingress after boot and after a host reboot. [CloudFront VPC origins](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-vpc-origins.html), [EC2 interfaces](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/network-interface-attachments.html), [AL2023 network service](https://docs.aws.amazon.com/linux/al2023/ug/networking-service.html).

3. Create two SSM **SecureString** entries with the default SSM KMS key. Store JSON string values under these names and record each exact integer version.

   | Parameter path | JSON fields |
   |---|---|
   | `/<stack>/runtime/app` | `API_KEY`, `OPENROUTER_API_KEY`, `FAQ_API_KEY`, `DCR_GRAPH_ID`, `DEMO_USERNAME`, `DEMO_PASSWORD_HASH`, optional `TOKEN` |
   | `/<stack>/runtime/retrieval` | `OPENROUTER_API_KEY`, `FAQ_API_KEY` |

   Use the same FAQ API key in both parameters and represent the DCR graph ID as a numeric string. Generate the Werkzeug `pbkdf2:sha256:600000` demo password hash using the prompted command in the [local setup guide](../README.md). The EC2 role reads those two parameter names and the controller checks the requested versions. It writes separate root-only raw environment files. The deploy role uses the names and version numbers. Keep credential values in SSM and keep the bootstrap, S3 objects, GitHub and image build contexts free of them.

4. Validate the reviewed bundle using the [FAQ maintenance workflow](../faq_search/README.md). Create a tar of the five regular files in the bundle's root and upload it under a new key in the artifact bucket's `bundles/` prefix. Record its SHA-256.

   ```sh
   python3 -m faq_search.knowledge_release validate "$DCR_BUNDLE_DIR"
   COPYFILE_DISABLE=1 tar -C "$DCR_BUNDLE_DIR" -cf reviewed-bundle.tar \
     manifest.json faq_qa_records.json faq_embeddings.npy faq_embeddings_meta.json questions_answers.txt
   shasum -a 256 reviewed-bundle.tar
   ```

5. Configure the GitHub `production` environment with the values below. Restrict the environment's deployment branches to `main`. Protect `main` with required checks and PR review. Automatic deployment requires an environment without a reviewer gate. Confirm SSM sees the host as managed and the CloudFront security group is in place before dispatching the first release.

   | GitHub environment variable | Value |
   |---|---|
   | `AWS_DEPLOY_ROLE_ARN` | Stack output `DeployRoleArn` |
   | `ECR_REPOSITORY_URI` | Stack output `RepositoryUri` |
   | `RELEASE_BUCKET` | Stack output `ArtifactBucket` |
   | `INSTANCE_ID` | Stack output `InstanceId` |
   | `APP_RUNTIME_PARAMETER_NAME`, `APP_RUNTIME_PARAMETER_VERSION` | App SecureString path and exact version |
   | `RETRIEVAL_RUNTIME_PARAMETER_NAME`, `RETRIEVAL_RUNTIME_PARAMETER_VERSION` | Retrieval SecureString path and exact version |
   | `KNOWLEDGE_BUNDLE_URI`, `KNOWLEDGE_BUNDLE_SHA256` | Reviewed tar S3 URI and SHA-256 |

6. After the first release, verify the app and retrieval health through the `DistributionDomain` output, authenticated demo access and the search API key gate. Update both retrieval Robots with the stable HTTPS effect URL as described in [the deployment guide](../docs/guides/DEPLOY.md). Check one fictional FAQ and one fictional Application Help conversation before inviting testers. The preflight needs representative concurrency to validate the `t3.micro` CPU and memory headroom. The deployment caps app memory at 384 MiB, retrieval at 256 MiB and the gateway at 64 MiB. Standard CPU credits cap surplus charges and can throttle sustained load.

## Release and recovery

PRs run repository checks. A main push repeats them for the merged commit and publishes through GitHub OIDC. A manual main dispatch can deploy a reviewed bundle or selected runtime versions. The OIDC role can execute the release command on this one instance. The host combines its own scoped SSM, ECR and S3 permissions to apply the release.

The publisher verifies the archive SHA-256, copies the five checked files into a temporary build context and builds the same bundle into both non-root Python images. The image build validates records, embeddings and internal checksums. The third image provides only gateway routing. The publisher resolves private ECR tags to immutable digests and conditionally writes the manifest, controller and Compose file under `releases/<commit>/<run>-<attempt>/`. The manifest binds all three images, the source commit, both bundle hashes, Compose hash and app/retrieval parameter selections.

The host verifies the controller and manifest checksums, locks the release directory, retrieves the exact approved parameter versions and stages the three images before replacing the Compose set. Its loopback gateway checks require the expected commit and bundle identity for both services and verify that protected routes require their respective credentials. The retrieval readiness request authenticates and omits its query to avoid calling a model. Once the checks pass, the controller updates its active release pointer.

If activation fails, the controller recreates and verifies the previous complete set. It stops the set on an unsuccessful first activation. An interrupted activation leaves a pending release pointer. The next release invocation resolves it before staging anything else. An operator can also run `release.py --recover` over SSM with the reviewed, checksum-verified controller after an interruption. If the rollback itself fails, inspect host state and the pending release. Retain current and previous ECR digests, S3 artifacts and runtime revisions. Rotate the shared retrieval key with a maintenance window so the DCR effect and both services can change together.

The CloudFront URL exposes `/health/live` and `/health/retrieval` with safe release identity. `/health/ready` requires app Basic credentials. `/api/faq/search/v3` requires the FAQ API key. The gateway disables access logs and CloudFront caching to keep application content out of shared logs and caches.
