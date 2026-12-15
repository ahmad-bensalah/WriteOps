# Flink with the S3 filesystem plugin enabled for durable checkpoints.
#
# The stock image ships flink-s3-fs-hadoop in /opt/flink/opt but Flink only loads filesystem
# plugins from /opt/flink/plugins. Copying it there is the documented installation step.
FROM flink:1.20.5-scala_2.12-java17

RUN mkdir -p /opt/flink/plugins/s3-fs-hadoop \
    && cp /opt/flink/opt/flink-s3-fs-hadoop-*.jar /opt/flink/plugins/s3-fs-hadoop/
