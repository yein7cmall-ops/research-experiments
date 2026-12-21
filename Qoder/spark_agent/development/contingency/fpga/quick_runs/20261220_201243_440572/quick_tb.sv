`timescale 1ns/1ps
module quick_tb;
reg clk=0,rst=1,start=0;reg [7:0] flags; reg [255:0] world;reg [31:0] randoms;reg flicker;reg [6:0] idx;wire done;wire [47:0] out;
learn dut(clk,rst,start,flags,world,randoms,flicker,idx,done,out);
always #1 clk=~clk;
integer n=0,fd,logfd;
initial begin
 fd=$fopen("vectors.in","r"); logfd=$fopen("trajectory.hex","w");if(!fd||!logfd)$fatal(1,"files");
 repeat(3)@(negedge clk);rst=0;
 while($fscanf(fd,"%h %h %h %d\n",flags,world,randoms,flicker)==4)begin
  idx=n%128;start=1;@(negedge clk);start=0;while(!done)@(negedge clk);
  if(^out===1'bx)$fatal(1,"unknown field at %0d",n);
  $fdisplay(logfd,"%012h",out);n=n+1;
 end
 if(n!=24064)$fatal(1,"incomplete %d",n);
 $fclose(logfd);$display("PASS RTL 24064");$finish;end
initial #150000000 $fatal(1,"timeout");
endmodule
`default_nettype wire
