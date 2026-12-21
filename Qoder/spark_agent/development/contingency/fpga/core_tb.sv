`timescale 1ns/1ps
module core_tb;
reg clk=0,rst=1,start=0;reg [7:0] flags; reg [255:0] world;reg [31:0] randoms;reg flicker;reg [6:0] idx;wire done;wire [47:0] out;
learn dut(clk,rst,start,flags,world,randoms,flicker,idx,done,out);
always #1 clk=~clk;
reg [47:0] expectstep;integer n=0,fd;
initial begin
fd=$fopen("in.txt","r");repeat(3)@(negedge clk);rst=0;
while($fscanf(fd,"%h %h %h %d %h\n",flags,world,randoms,flicker,expectstep)==5)begin
 idx=n%128;start=1;@(negedge clk);start=0;while(!done)@(negedge clk);
 if(out!==expectstep)$fatal(1,"step %d actual %h expected %h gain %d prior %h pred %h",n,out,expectstep,dut.gain[dut.id],dut.prior,dut.pred);
 n=n+1;
end
if(n!=12032)$fatal(1,"incomplete %d",n);
$display("PASS %d",n);$finish;end
initial #60000000 $fatal(1,"timeout");
endmodule
