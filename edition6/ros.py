"""Two processes in an isolated ROS 2 container. Test sensor QoS and CDR readback."""
import json
from pathlib import Path
import subprocess
import sys
import time

import rclpy
from rclpy.qos import qos_profile_sensor_data
from rclpy.serialization import serialize_message
from std_msgs.msg import Float32


def main():
    wire = json.loads(Path('/results/wire.json').read_text())
    value = json.loads(Path('/results/measurement.json').read_text())['value']
    rclpy.init()
    writer = len(sys.argv)>1
    node = rclpy.create_node('oaif_writer' if writer else 'oaif_reader')
    topic = '/oaif/bench/speed'
    deadline = time.monotonic()+25
    child = None
    try:
        if writer:
            pub = node.create_publisher(Float32,topic,qos_profile_sensor_data)
            while time.monotonic()<deadline:
                pub.publish(Float32(data=value))
                rclpy.spin_once(node,timeout_sec=0.1)
            return
        samples = []
        node.create_subscription(Float32,topic,samples.append,qos_profile_sensor_data)
        child = subprocess.Popen([sys.executable,__file__,'writer'])
        while len(samples)<3 and time.monotonic()<deadline:
            rclpy.spin_once(node,timeout_sec=0.2)
        if len(samples)<3 or any(s.data!=value or serialize_message(s).hex()!=wire['cdr'] for s in samples):
            raise RuntimeError('sensor delivery or CDR mismatch')
        print(json.dumps({'samples':len(samples),'cdr':wire['cdr'],'kmh':value}))
    finally:
        if child:
            child.terminate()
            child.wait(timeout=5)
        node.destroy_node()
        rclpy.shutdown()


if __name__=='__main__':
    main()
